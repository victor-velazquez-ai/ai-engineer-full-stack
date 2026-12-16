from __future__ import annotations

import secrets
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


def _compose(*arguments: str, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *arguments],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=capture,
    )


@pytest.mark.docker
def test_stack_real_salud_trabajo_persistencia_y_usuario() -> None:
    secret_file = ROOT / ".secrets" / "jwt_active"
    secret_file.parent.mkdir(parents=True, exist_ok=True)
    if not secret_file.exists():
        secret_file.write_text(secrets.token_urlsafe(48), encoding="utf-8")

    _compose("config", "-q")
    _compose("build", "api")
    try:
        _compose("up", "-d", "--wait", "--no-build")
        with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=5) as response:
            assert response.status == 200
        uid = _compose("run", "--rm", "--no-deps", "--entrypoint", "python", "api", "-c", "import os; print(os.getuid())", capture=True)
        assert int(uid.stdout.strip()) != 0

        _compose("exec", "-T", "api", "python", "-m", "alembic", "upgrade", "head")
        _compose("exec", "-T", "api", "python", "-c", "import asyncio; from criba_intake.persistence.seeds import seed_with_new_session; asyncio.run(seed_with_new_session())")
        before = _compose("exec", "-T", "postgres", "psql", "-U", "criba", "-d", "criba", "-Atc", "select count(*) from applications", capture=True).stdout.strip()
        _compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "postgres")
        after = _compose("exec", "-T", "postgres", "psql", "-U", "criba", "-d", "criba", "-Atc", "select count(*) from applications", capture=True).stdout.strip()
        assert before == after == "3"

        marker = "criba:worker:prueba-docker"
        _compose("exec", "-T", "api", "python", "-c", f"from criba_intake.jobs.actors import container_probe; container_probe.send('{marker}')")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            found = _compose("exec", "-T", "redis", "redis-cli", "GET", marker, capture=True).stdout.strip()
            if found:
                break
            time.sleep(0.25)
        else:
            pytest.fail("El worker no consumió el trabajo de comprobación")
    finally:
        _compose("down")
