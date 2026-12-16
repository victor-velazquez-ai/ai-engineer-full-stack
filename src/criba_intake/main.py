from __future__ import annotations

import itertools

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from criba_intake.api.errors import install_error_handlers
from criba_intake.api.routes_auth import router as auth_router
from criba_intake.api.routes_cvs import router as cvs_router
from criba_intake.api.routes_health import router as health_router
from criba_intake.api.routes_jobs import router as jobs_router
from criba_intake.api.routes_panel import router as panel_router
from criba_intake.api.routes_vacantes import router as vacancies_router
from criba_intake.core.config import Settings


_request_numbers = itertools.count(1)


class RequestContextMiddleware:
    """Añade request ID sin envolver ni almacenar en buffer un stream SSE."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = Headers(scope=scope).get("x-request-id") or f"request-{next(_request_numbers):06d}"
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        await self.app(scope, receive, send_with_request_id)


class SecurityHeadersMiddleware:
    """Cabeceras seguras que también cubren errores y preflight."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                if scope.get("path", "").startswith("/simulacion/idp"):
                    headers["Content-Security-Policy"] = "frame-ancestors 'none'"
            await send(message)

        await self.app(scope, receive, send_with_headers)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Criba Intake API",
        version="0.1.0",
        description="CASO FICTICIO · CVs sintéticos · FS1",
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(Settings.from_env().cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    install_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(health_router)
    app.include_router(cvs_router)
    app.include_router(vacancies_router)
    app.include_router(panel_router)
    app.include_router(jobs_router)
    return app


app = create_app()


def run() -> None:
    from criba_intake.server import main

    main()
