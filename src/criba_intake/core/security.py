from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials


@dataclass(frozen=True, slots=True)
class RecruiterPrincipal:
    username: str
    tenant_id: str
    company: str


_RECRUITERS = {
    "sofia": ("sofia1234", "meridian-logistics", "Meridian Logistics"),
    "marcus": ("marcus1234", "northstar-health", "Northstar Health"),
}
_basic = HTTPBasic(auto_error=False)


async def get_principal(
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(_basic),
) -> RecruiterPrincipal:
    from criba_intake.api.errors import AppError

    if credentials is None or credentials.username not in _RECRUITERS:
        raise AppError(401, "authentication_required", "Se requieren credenciales válidas.", {"WWW-Authenticate": "Basic"})
    expected_password, tenant_id, company = _RECRUITERS[credentials.username]
    if not secrets.compare_digest(credentials.password.encode(), expected_password.encode()):
        raise AppError(401, "authentication_required", "Se requieren credenciales válidas.", {"WWW-Authenticate": "Basic"})
    request.state.principal = credentials.username
    return RecruiterPrincipal(credentials.username, tenant_id, company)
