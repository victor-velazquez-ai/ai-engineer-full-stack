from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from criba_intake.core.security import JWT_AUDIENCE, JWT_ISSUER, AuditStore, KeyRing, LoginRateLimiter, _secret, get_key_ring, get_login_limiter, user_by_name
from criba_intake.main import app

pytestmark = pytest.mark.security


def _login(client, username: str, password: str):
    return client.post("/auth/login", json={"username": username, "password": password})


def test_password_login_issues_short_lived_bearer_with_public_claims(client) -> None:
    response = _login(client, "sofia", "sofia1234")
    assert response.status_code == 200
    token = response.json()["access_token"]
    claims = get_key_ring().decode(token)
    assert claims["tid"] == "meridian-logistics"
    assert claims["role"] == "reclutador"
    assert claims["scope"] == "profiles:read profiles:write"
    assert claims["exp"] - claims["iat"] == 300
    assert "password" not in claims


def test_login_error_is_generic_and_sixth_failure_is_limited(client) -> None:
    limiter = LoginRateLimiter()
    app.dependency_overrides[get_login_limiter] = lambda: limiter
    try:
        failures = [_login(client, "sofia", "incorrecta") for _ in range(6)]
    finally:
        app.dependency_overrides.pop(get_login_limiter, None)
    assert [item.status_code for item in failures] == [401, 401, 401, 401, 401, 429]
    assert failures[0].json()["message"] == "Se requieren credenciales válidas."
    assert int(failures[-1].headers["retry-after"]) >= 1


@pytest.mark.parametrize("mutation", ["signature", "issuer", "audience", "expired", "unknown-kid"])
def test_invalid_tokens_fail_closed(client, mutation: str) -> None:
    ring = get_key_ring()
    user = user_by_name("sofia")
    assert user is not None
    token = ring.issue(user)
    if mutation == "signature":
        token = token[:-1] + ("A" if token[-1] != "A" else "B")
    else:
        now = datetime.now(UTC)
        claims = {"sub": user.subject, "preferred_username": user.username, "tid": user.tenant_id, "company": user.company, "role": user.role, "scope": " ".join(user.scopes), "iss": "otro" if mutation == "issuer" else JWT_ISSUER, "aud": "otra" if mutation == "audience" else JWT_AUDIENCE, "iat": now - timedelta(minutes=10), "nbf": now - timedelta(minutes=10), "exp": now - timedelta(minutes=1) if mutation == "expired" else now + timedelta(minutes=5), "jti": "prueba"}
        kid = "desconocida" if mutation == "unknown-kid" else ring.active_kid
        token = jwt.encode(claims, "x" * 48, algorithm="HS256", headers={"kid": kid})
    response = client.get("/panel/postulaciones", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_local_oidc_rejects_wrong_state_then_accepts_fresh_code_pkce(client) -> None:
    first = client.post("/auth/provider/start").json()
    issued = client.post("/simulacion/idp/authorize", json=first | {"username": "sofia"}).json()
    rejected = client.get("/auth/callback", params={"code": issued["code"], "state": "estado-equivocado-largo"})
    assert rejected.status_code == 400
    second = client.post("/auth/provider/start").json()
    issued_again = client.post("/simulacion/idp/authorize", json=second | {"username": "sofia"}).json()
    accepted = client.get("/auth/callback", params={"code": issued_again["code"], "state": issued_again["state"]})
    assert accepted.status_code == 200
    assert accepted.json()["simulation"] is True
    assert accepted.json()["id_token"] != accepted.json()["access_token"]
    assert client.get("/auth/callback", params={"code": issued_again["code"], "state": issued_again["state"]}).status_code == 400


def test_tenant_and_role_are_enforced_by_real_routes(client, sofia_auth, marcus_auth, read_only_auth) -> None:
    assert client.get("/vacantes/vac-meridian-ops-001/candidatos", auth=sofia_auth).status_code == 200
    assert client.get("/vacantes/vac-meridian-ops-001/candidatos", auth=marcus_auth).status_code == 404
    denied = client.patch("/panel/extracciones/ext-cv-meridian-diana/campos/current_title", auth=read_only_auth, json={"value": "Operaciones"})
    assert denied.status_code == 403


def test_cors_allowlist_and_security_headers(client) -> None:
    allowed = client.options("/panel/postulaciones", headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "GET"})
    denied = client.options("/panel/postulaciones", headers={"Origin": "https://evil.invalid", "Access-Control-Request-Method": "GET"})
    assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
    assert "access-control-allow-origin" not in denied.headers
    assert allowed.headers["x-content-type-options"] == "nosniff"
    assert allowed.headers["referrer-policy"] == "no-referrer"


def test_rotation_overlaps_then_retires_previous_key() -> None:
    user = user_by_name("sofia")
    assert user is not None
    ring = KeyRing({"vieja": "v" * 48}, "vieja")
    old_token = ring.issue(user)
    ring.rotate("nueva", "n" * 48)
    new_token = ring.issue(user)
    assert ring.decode(old_token)["sub"] == ring.decode(new_token)["sub"]
    assert jwt.get_unverified_header(new_token)["kid"] == "nueva"
    ring.retire("vieja")
    with pytest.raises(jwt.PyJWTError):
        ring.decode(old_token)


def test_audit_schema_refuses_sensitive_fields() -> None:
    audit = AuditStore()
    event = audit.record(request_id="request-test", event="login", subject="sofia", tenant="meridian-logistics", role="reclutador", outcome="allowed", reason_code="ok", kid="docente")
    assert event.subject == "sofia"
    with pytest.raises(ValueError):
        audit.record(password="no")


def test_secret_file_takes_precedence_and_environment_remains_fallback(tmp_path, monkeypatch) -> None:
    secret_file = tmp_path / "jwt_active"
    secret_file.write_text("archivo-" + "a" * 40, encoding="utf-8")
    monkeypatch.setenv("CRIBA_JWT_SECRET_ACTIVE_FILE", str(secret_file))
    monkeypatch.setenv("CRIBA_JWT_SECRET_ACTIVE", "entorno-" + "b" * 40)
    assert _secret("CRIBA_JWT_SECRET_ACTIVE") == "archivo-" + "a" * 40

    monkeypatch.delenv("CRIBA_JWT_SECRET_ACTIVE_FILE")
    assert _secret("CRIBA_JWT_SECRET_ACTIVE") == "entorno-" + "b" * 40
