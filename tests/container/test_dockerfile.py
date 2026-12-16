from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
DOCKERIGNORE = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

PYTHON_IMAGE = (
    "python:3.12-slim@sha256:"
    "5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
)
UV_IMAGE = (
    "ghcr.io/astral-sh/uv:0.13.16@sha256:"
    "492bbd8e3e2c99944a4c1d7b27710e89394d969552b744997797029223094c09"
)


def _position(fragment: str) -> int:
    position = DOCKERFILE.find(fragment)
    assert position >= 0, f"Falta en Dockerfile: {fragment}"
    return position


def test_dockerfile_fija_bases_y_usa_varias_etapas() -> None:
    assert DOCKERFILE.startswith("# syntax=docker/dockerfile:1")
    assert DOCKERFILE.count(f"FROM {PYTHON_IMAGE}") == 2
    assert re.search(rf"FROM {re.escape(PYTHON_IMAGE)} AS builder", DOCKERFILE)
    assert re.search(rf"FROM {re.escape(PYTHON_IMAGE)} AS runtime", DOCKERFILE)
    assert f"COPY --from={UV_IMAGE} /uv /uvx /bin/" in DOCKERFILE


def test_lock_y_dependencias_preceden_a_la_fuente() -> None:
    lock = _position("COPY pyproject.toml uv.lock ./")
    dependencies = _position("uv sync --frozen --no-install-project --no-dev")
    source = _position("COPY src ./src")
    project = _position("uv sync --frozen --no-dev --no-editable")
    assert lock < dependencies < source < project
    assert "UV_COMPILE_BYTECODE=1" in DOCKERFILE
    assert "UV_LINK_MODE=copy" in DOCKERFILE


def test_runtime_es_minimo_sin_privilegios_y_con_salud() -> None:
    runtime = DOCKERFILE.split(f"FROM {PYTHON_IMAGE} AS runtime", maxsplit=1)[1]
    assert "apt-get" not in runtime
    assert "curl" not in runtime.lower()
    assert "COPY --from=builder --chown=10001:10001 /app/.venv /app/.venv" in runtime
    assert re.search(r"^USER 10001:10001$", runtime, re.MULTILINE)
    assert runtime.rfind("USER 10001:10001") < runtime.rfind("HEALTHCHECK") < runtime.rfind("CMD [")
    assert "urllib.request" in runtime
    assert 'CMD ["uvicorn", "criba_intake.main:app"' in runtime


def test_dockerfile_no_declara_secretos() -> None:
    declarations = "\n".join(
        line for line in DOCKERFILE.splitlines() if re.match(r"^\s*(ARG|ENV)\s", line)
    )
    assert not re.search(r"secret|password|token|api[_-]?key", declarations, re.IGNORECASE)


def test_contexto_excluye_archivos_pesados_y_sensibles() -> None:
    required = {
        ".git",
        ".venv",
        "frontend/node_modules",
        "frontend/.next",
        ".pytest_tmp*",
        ".pytest_cache*",
        "curso-*_pytest",
        ".secrets",
        ".env",
        ".env.*",
        "!.env.example",
        "video-studio",
    }
    assert required <= set(DOCKERIGNORE)
    assert "node_modules" in DOCKERIGNORE
