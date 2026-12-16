from __future__ import annotations

import secrets
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from criba_intake.api.errors import AppError
from criba_intake.core.security import AuditStore, KeyRing, LoginRateLimiter, authenticate_user, get_audit_store, get_key_ring, get_login_limiter, pkce_challenge, user_by_name

router = APIRouter(tags=["Autenticación FS11"])
SIMULATION_LABEL = "SIMULACIÓN · proveedor de identidad falso local"
REDIRECT_URI = "http://127.0.0.1:3000/auth/callback"


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 300


class ProviderStart(BaseModel):
    simulation: bool = True
    label: str = SIMULATION_LABEL
    authorize_endpoint: str = "/simulacion/idp/authorize"
    client_id: str = "criba-frontend"
    redirect_uri: str = REDIRECT_URI
    state: str
    nonce: str
    code_challenge: str
    code_challenge_method: str = "S256"


class AuthorizeRequest(BaseModel):
    client_id: str
    redirect_uri: str
    state: str
    nonce: str
    code_challenge: str
    code_challenge_method: str
    username: str = "sofia"


class AuthorizationCode(BaseModel):
    simulation: bool = True
    label: str = SIMULATION_LABEL
    redirect_uri: str
    code: str
    state: str


class TokenExchange(BaseModel):
    grant_type: str = "authorization_code"
    client_id: str
    redirect_uri: str
    code: str
    code_verifier: str


class ProviderTokens(BaseModel):
    simulation: bool = True
    label: str = SIMULATION_LABEL
    access_token: str
    id_token: str
    token_type: str = "bearer"
    expires_in: int = 300


@dataclass(slots=True)
class PendingTransaction:
    verifier: str
    nonce: str


@dataclass(slots=True)
class PendingCode:
    username: str
    redirect_uri: str
    challenge: str
    nonce: str


class FakeIdentityProvider:
    def __init__(self) -> None:
        self.transactions: dict[str, PendingTransaction] = {}
        self.codes: dict[str, PendingCode] = {}

    def start(self) -> ProviderStart:
        verifier = secrets.token_urlsafe(48)
        state = secrets.token_urlsafe(24)
        nonce = secrets.token_urlsafe(24)
        self.transactions[state] = PendingTransaction(verifier, nonce)
        return ProviderStart(state=state, nonce=nonce, code_challenge=pkce_challenge(verifier))

    def authorize(self, request: AuthorizeRequest) -> AuthorizationCode:
        if request.client_id != "criba-frontend" or request.redirect_uri != REDIRECT_URI or request.code_challenge_method != "S256" or user_by_name(request.username) is None:
            raise AppError(400, "invalid_authorization_request", "Solicitud de autorización inválida.")
        code = secrets.token_urlsafe(24)
        self.codes[code] = PendingCode(request.username, request.redirect_uri, request.code_challenge, request.nonce)
        return AuthorizationCode(redirect_uri=request.redirect_uri, code=code, state=request.state)

    def exchange(self, request: TokenExchange, key_ring: KeyRing) -> tuple[ProviderTokens, str]:
        code = self.codes.pop(request.code, None)
        if code is None or request.grant_type != "authorization_code" or request.client_id != "criba-frontend" or request.redirect_uri != code.redirect_uri or not secrets.compare_digest(pkce_challenge(request.code_verifier), code.challenge):
            raise AppError(400, "invalid_grant", "El código o el verificador no son válidos.")
        user = user_by_name(code.username)
        assert user is not None
        return ProviderTokens(access_token=key_ring.issue(user), id_token=key_ring.issue_id_token(user, code.nonce)), code.username

    def callback(self, code: str, state: str, key_ring: KeyRing) -> tuple[ProviderTokens, str]:
        transaction = self.transactions.pop(state, None)
        pending = self.codes.get(code)
        if transaction is None or pending is None or not secrets.compare_digest(transaction.nonce, pending.nonce):
            raise AppError(400, "invalid_state", "La transacción de acceso no es válida.")
        return self.exchange(TokenExchange(client_id="criba-frontend", redirect_uri=REDIRECT_URI, code=code, code_verifier=transaction.verifier), key_ring)


@lru_cache
def get_fake_idp() -> FakeIdentityProvider:
    return FakeIdentityProvider()


@router.post("/auth/login", response_model=TokenResponse, responses={401: {}, 429: {}})
async def login(payload: LoginRequest, request: Request, limiter: Annotated[LoginRateLimiter, Depends(get_login_limiter)], key_ring: Annotated[KeyRing, Depends(get_key_ring)], audit: Annotated[AuditStore, Depends(get_audit_store)]) -> TokenResponse:
    client_host = request.client.host if request.client else "local"
    limiter_key = f"{payload.username.lower()}:{client_host}"
    user = authenticate_user(payload.username, payload.password)
    request_id = getattr(request.state, "request_id", "request-unknown")
    if user is None:
        retry_after = limiter.register_failure(limiter_key)
        if retry_after is not None:
            audit.record(request_id=request_id, event="login_limited", subject=payload.username, tenant=None, role=None, outcome="denied", reason_code="rate_limit", kid=None)
            raise AppError(429, "rate_limited", "Demasiados intentos. Intenta más tarde.", {"Retry-After": str(retry_after)})
        audit.record(request_id=request_id, event="login_failed", subject=payload.username, tenant=None, role=None, outcome="denied", reason_code="invalid_credentials", kid=None)
        raise AppError(401, "authentication_required", "Se requieren credenciales válidas.", {"WWW-Authenticate": "Bearer"})
    limiter.clear(limiter_key)
    audit.record(request_id=request_id, event="login_succeeded", subject=user.username, tenant=user.tenant_id, role=user.role, outcome="allowed", reason_code="credentials_valid", kid=key_ring.active_kid)
    return TokenResponse(access_token=key_ring.issue(user))


@router.post("/auth/provider/start", response_model=ProviderStart)
async def provider_start(idp: Annotated[FakeIdentityProvider, Depends(get_fake_idp)]) -> ProviderStart:
    return idp.start()


@router.post("/simulacion/idp/authorize", response_model=AuthorizationCode)
async def provider_authorize(payload: AuthorizeRequest, idp: Annotated[FakeIdentityProvider, Depends(get_fake_idp)]) -> AuthorizationCode:
    return idp.authorize(payload)


@router.post("/simulacion/idp/token", response_model=ProviderTokens)
async def provider_token(payload: TokenExchange, idp: Annotated[FakeIdentityProvider, Depends(get_fake_idp)], key_ring: Annotated[KeyRing, Depends(get_key_ring)]) -> ProviderTokens:
    return idp.exchange(payload, key_ring)[0]


@router.get("/auth/callback", response_model=ProviderTokens)
async def provider_callback(request: Request, code: Annotated[str, Query(min_length=10)], state: Annotated[str, Query(min_length=10)], idp: Annotated[FakeIdentityProvider, Depends(get_fake_idp)], key_ring: Annotated[KeyRing, Depends(get_key_ring)], audit: Annotated[AuditStore, Depends(get_audit_store)]) -> ProviderTokens:
    try:
        tokens, username = idp.callback(code, state, key_ring)
    except AppError:
        audit.record(request_id=getattr(request.state, "request_id", "request-unknown"), event="oauth_callback", subject=None, tenant=None, role=None, outcome="denied", reason_code="invalid_state_or_code", kid=None)
        raise
    user = user_by_name(username)
    assert user is not None
    audit.record(request_id=getattr(request.state, "request_id", "request-unknown"), event="oauth_callback", subject=user.username, tenant=user.tenant_id, role=user.role, outcome="allowed", reason_code="code_exchanged", kid=key_ring.active_kid)
    return tokens


def reset_auth_flows() -> None:
    get_fake_idp.cache_clear()
