from __future__ import annotations

import itertools

from fastapi import FastAPI, Request

from criba_intake.api.errors import install_error_handlers
from criba_intake.api.routes_cvs import router as cvs_router
from criba_intake.api.routes_health import router as health_router
from criba_intake.api.routes_vacantes import router as vacancies_router


_request_numbers = itertools.count(1)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Criba Intake API",
        version="0.1.0",
        description="CASO FICTICIO · CVs sintéticos · FS1",
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or f"request-{next(_request_numbers):06d}"
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(cvs_router)
    app.include_router(vacancies_router)
    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("criba_intake.main:app", host="127.0.0.1", port=8000, reload=False)
