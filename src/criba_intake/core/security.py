from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Annotated, Callable

import jwt
from fastapi import Depends, Request, Security
from fastapi.security import OAuth2PasswordBearer, SecurityScopes

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "https://criba.local"
JWT_AUDIENCE = "criba-api"
JWT_TTL_SECONDS = 300
SCRYPT_N = 16_384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_MAXMEM = 32 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class RecruiterPrincipal:
    username: str
    tenant_id: str
    company: str
    role: str
    scopes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class UserRecord:
    username: str
    subject: str
    tenant_id: str
    company: str
    role: str
    scopes: tuple[str, ...]
    salt_hex: str
    password_hash_hex: str


# Fixtures sintéticas: sólo se versionan sal y derivación, nunca la contraseña.
_USERS = {
    "sofia": UserRecord("sofia", "usr-sofia", "meridian-logistics", "Meridian Logistics", "reclutador", ("profiles:read", "profiles:write"), "00112233445566778899aabbccddeeff", "739ada57ea21ffa9236628ea5d4653852eff882eadff178d32a9bb26ec2cf577"),
    "marcus": UserRecord("marcus", "usr-marcus", "northstar-health", "Northstar Health", "reclutador", ("profiles:read", "profiles:write"), "102132435465768798a9bacbdcedfe0f", "b56c4befd0dca838b8db089e55bf18d4faa21b322def4ab30333791ce2b27404"),
    "solo_lectura": UserRecord("solo_lectura", "usr-solo-lectura", "meridian-logistics", "Meridian Logistics", "solo_lectura", ("profiles:read",), "fedcba98765432100123456789abcdef", "3dc92d759cbd7c471cc6a44685c3185ffaa1c5eb73ae3a3f2225a47371d88bc2"),
}
_ALLOWED_ROLES = frozenset({"reclutador", "solo_lectura"})


class IdentityRepository:
    """Repositorio mínimo; el archivo local durable también queda ignorado."""

    def __init__(self, users: dict[str, UserRecord]) -> None:
        self._users = users

    @classmethod
    def from_json(cls, path: Path) -> IdentityRepository:
        document = json.loads(path.read_text(encoding="utf-8"))
        users = {
            item["username"]: UserRecord(
                username=item["username"], subject=item["subject"],
                tenant_id=item["tenant_id"], company=item["company"],
                role=item["role"], scopes=tuple(item["scopes"]),
                salt_hex=item["salt_hex"], password_hash_hex=item["password_hash_hex"],
            )
            for item in document["users"]
        }
        return cls(users)

    def by_name(self, username: str) -> UserRecord | None:
        return self._users.get(username)


@lru_cache
def get_identity_repository() -> IdentityRepository:
    raw = os.environ.get("CRIBA_IDENTITY_PATH", "").strip()
    return IdentityRepository.from_json(Path(raw)) if raw else IdentityRepository(_USERS)


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    chosen_salt = salt or secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode(), salt=chosen_salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN, maxmem=SCRYPT_MAXMEM)
    return chosen_salt, derived


def authenticate_user(username: str, password: str) -> UserRecord | None:
    record = get_identity_repository().by_name(username)
    if record is None:
        hash_password(password, bytes.fromhex("aabbccddeeff00112233445566778899"))
        return None
    _, candidate = hash_password(password, bytes.fromhex(record.salt_hex))
    return record if hmac.compare_digest(candidate, bytes.fromhex(record.password_hash_hex)) else None


def user_by_name(username: str) -> UserRecord | None:
    return get_identity_repository().by_name(username)


@dataclass(frozen=True, slots=True)
class AuditEvent:
    timestamp: str
    request_id: str
    event: str
    subject: str | None
    tenant: str | None
    role: str | None
    outcome: str
    reason_code: str
    kid: str | None


class AuditStore:
    _FORBIDDEN = frozenset({"password", "token", "secret", "cookie", "hash"})

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._events: list[AuditEvent] = []
        self._lock = RLock()

    def record(self, **fields: str | None) -> AuditEvent:
        if self._FORBIDDEN.intersection(fields):
            raise ValueError("La auditoría no acepta valores sensibles")
        event = AuditEvent(timestamp=datetime.now(UTC).isoformat(), **fields)
        with self._lock:
            self._events.append(event)
            if self._path:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as output:
                    output.write(json.dumps(asdict(event), ensure_ascii=False, sort_keys=True) + "\n")
        return event

    def events(self) -> tuple[AuditEvent, ...]:
        with self._lock:
            return tuple(self._events)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


class LoginRateLimiter:
    def __init__(self, limit: int = 5, window_seconds: int = 60, clock: Callable[[], float] = monotonic) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = RLock()

    def register_failure(self, key: str) -> int | None:
        now = self._clock()
        with self._lock:
            failures = self._failures[key]
            while failures and failures[0] <= now - self.window_seconds:
                failures.popleft()
            failures.append(now)
            return max(1, int(self.window_seconds - (now - failures[0]))) if len(failures) > self.limit else None

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class KeyRing:
    def __init__(self, keys: dict[str, str], active_kid: str) -> None:
        if active_kid not in keys or not all(len(value) >= 32 for value in keys.values()):
            raise ValueError("Cada clave docente debe tener al menos 32 caracteres")
        self._keys = dict(keys)
        self.active_kid = active_kid

    @property
    def kids(self) -> tuple[str, ...]:
        return tuple(self._keys)

    def rotate(self, kid: str, secret: str) -> None:
        if len(secret) < 32:
            raise ValueError("La clave nueva es demasiado corta")
        self._keys[kid] = secret
        self.active_kid = kid

    def retire(self, kid: str) -> None:
        if kid == self.active_kid:
            raise ValueError("No se puede retirar la clave activa")
        self._keys.pop(kid, None)

    def issue(self, user: UserRecord, now: datetime | None = None) -> str:
        issued = now or datetime.now(UTC)
        claims = {"sub": user.subject, "preferred_username": user.username, "tid": user.tenant_id, "company": user.company, "role": user.role, "scope": " ".join(user.scopes), "iss": JWT_ISSUER, "aud": JWT_AUDIENCE, "iat": issued, "nbf": issued, "exp": issued + timedelta(seconds=JWT_TTL_SECONDS), "jti": secrets.token_urlsafe(16)}
        return jwt.encode(claims, self._keys[self.active_kid], algorithm=JWT_ALGORITHM, headers={"kid": self.active_kid})

    def decode(self, token: str) -> dict[str, object]:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != JWT_ALGORITHM:
            raise jwt.InvalidAlgorithmError("Algoritmo no permitido")
        kid = header.get("kid")
        if not isinstance(kid, str) or kid not in self._keys:
            raise jwt.InvalidKeyError("kid desconocido")
        return jwt.decode(token, self._keys[kid], algorithms=[JWT_ALGORITHM], issuer=JWT_ISSUER, audience=JWT_AUDIENCE, options={"require": ["sub", "tid", "role", "scope", "iss", "aud", "iat", "nbf", "exp", "jti"]})

    def issue_id_token(self, user: UserRecord, nonce: str, now: datetime | None = None) -> str:
        issued = now or datetime.now(UTC)
        claims = {"sub": user.subject, "preferred_username": user.username, "nonce": nonce, "iss": "https://criba.local/simulacion/idp", "aud": "criba-frontend", "iat": issued, "nbf": issued, "exp": issued + timedelta(seconds=JWT_TTL_SECONDS), "jti": secrets.token_urlsafe(16)}
        return jwt.encode(claims, self._keys[self.active_kid], algorithm=JWT_ALGORITHM, headers={"kid": self.active_kid})


def _secret(name: str) -> str:
    file_name = os.environ.get(f"{name}_FILE", "").strip()
    if file_name:
        path = Path(file_name)
        if path.is_file():
            file_value = path.read_text(encoding="utf-8").strip()
            if len(file_value) >= 32:
                return file_value
    value = os.environ.get(name, "")
    return value if len(value) >= 32 else secrets.token_urlsafe(48)


@lru_cache
def get_key_ring() -> KeyRing:
    return KeyRing({"docente-2026-01": _secret("CRIBA_JWT_SECRET_PREVIOUS"), "docente-2026-02": _secret("CRIBA_JWT_SECRET_ACTIVE")}, "docente-2026-02")


@lru_cache
def get_audit_store() -> AuditStore:
    raw = os.environ.get("CRIBA_AUDIT_PATH", "").strip()
    return AuditStore(Path(raw) if raw else None)


@lru_cache
def get_login_limiter() -> LoginRateLimiter:
    return LoginRateLimiter()


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", scopes={"profiles:read": "Leer perfiles del tenant", "profiles:write": "Corregir perfiles del tenant"}, auto_error=False)


async def get_principal(request: Request, security_scopes: SecurityScopes, token: Annotated[str | None, Security(oauth2_scheme)], key_ring: Annotated[KeyRing, Depends(get_key_ring)], audit: Annotated[AuditStore, Depends(get_audit_store)]) -> RecruiterPrincipal:
    from criba_intake.api.errors import AppError
    try:
        if not token:
            raise jwt.InvalidTokenError("Falta bearer")
        claims = key_ring.decode(token)
        role = claims.get("role")
        raw_scopes = claims.get("scope")
        if role not in _ALLOWED_ROLES or not isinstance(raw_scopes, str):
            raise jwt.InvalidTokenError("Principal inválido")
        granted = tuple(raw_scopes.split())
        principal = RecruiterPrincipal(username=str(claims.get("preferred_username", claims["sub"])), tenant_id=str(claims["tid"]), company=str(claims.get("company", "")), role=str(role), scopes=granted)
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        audit.record(request_id=getattr(request.state, "request_id", "request-unknown"), event="token_invalid", subject=None, tenant=None, role=None, outcome="denied", reason_code="invalid_bearer", kid=None)
        raise AppError(401, "authentication_required", "Se requieren credenciales válidas.", {"WWW-Authenticate": "Bearer"}) from None
    if any(scope not in principal.scopes for scope in security_scopes.scopes):
        audit.record(request_id=getattr(request.state, "request_id", "request-unknown"), event="authorization_denied", subject=principal.username, tenant=principal.tenant_id, role=principal.role, outcome="denied", reason_code="insufficient_scope", kid=None)
        raise AppError(403, "forbidden", "No tienes permiso para realizar esta acción.")
    request.state.principal = principal.username
    return principal


PrincipalDependency = Annotated[RecruiterPrincipal, Depends(get_principal)]
WritePrincipalDependency = Annotated[RecruiterPrincipal, Security(get_principal, scopes=["profiles:write"])]


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def reset_security_services() -> None:
    get_identity_repository.cache_clear()
    get_key_ring.cache_clear()
    get_audit_store.cache_clear()
    get_login_limiter.cache_clear()
