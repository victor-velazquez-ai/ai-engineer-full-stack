from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from criba_intake.domain.models import ErrorResponse


@dataclass(slots=True)
class AppError(Exception):
    status_code: int
    code: str
    message: str
    headers: dict[str, str] = field(default_factory=dict)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "request-unknown")


def _response(request: Request, status_code: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    body = ErrorResponse(code=code, message=message, request_id=_request_id(request))
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _response(request, exc.status_code, exc.code, exc.message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        request.state.validation_errors = _safe_error_locations(exc.errors())
        return _response(request, 422, "validation_error", "La solicitud no cumple el contrato.")


def _safe_error_locations(errors: list[dict[str, Any]]) -> list[str]:
    return [".".join(str(part) for part in error.get("loc", ())) for error in errors]
