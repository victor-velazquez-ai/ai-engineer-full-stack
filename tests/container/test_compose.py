from __future__ import annotations

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
COMPOSE_TEXT = (ROOT / "compose.yaml").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load(COMPOSE_TEXT)
SERVICES = COMPOSE["services"]


def test_compose_define_stack_y_recursos() -> None:
    assert "version" not in COMPOSE
    assert {"api", "worker", "postgres", "redis"} <= SERVICES.keys()
    assert SERVICES["api"]["image"] == SERVICES["worker"]["image"] == "criba-api:fs6"
    assert SERVICES["api"]["build"] == SERVICES["worker"]["build"]
    assert SERVICES["worker"]["command"] == ["python", "-m", "criba_intake.jobs.worker"]
    expected = {"api": "512M", "worker": "384M", "postgres": "768M", "redis": "128M"}
    assert {
        name: SERVICES[name]["deploy"]["resources"]["limits"]["memory"]
        for name in expected
    } == expected


def test_digests_puertos_y_nombres_heredados_se_conservan() -> None:
    assert SERVICES["postgres"]["image"] == (
        "pgvector/pgvector:0.8.7-pg18-bookworm@sha256:"
        "38681dc6eaf55308e2a4c6de392d131652dcfac70e1263e35cd9b5ea3fe39782"
    )
    assert SERVICES["redis"]["image"] == (
        "redis:8.4.8-alpine3.22@sha256:"
        "35b3979c49e47dd206645bf8416fad4f93dd7527f925a6426a2594cf16bf6e63"
    )
    assert SERVICES["postgres"]["container_name"] == "criba-pg"
    assert SERVICES["redis"]["container_name"] == "criba-redis"
    assert SERVICES["postgres"]["ports"] == ["127.0.0.1:55432:5432"]
    assert SERVICES["redis"]["ports"] == ["127.0.0.1:56379:6379"]
    assert SERVICES["api"]["ports"] == ["127.0.0.1:8000:8000"]


def test_dependencias_sanas_y_conexiones_internas() -> None:
    for name in ("api", "worker"):
        assert SERVICES[name]["depends_on"] == {
            "postgres": {"condition": "service_healthy"},
            "redis": {"condition": "service_healthy"},
        }
        environment = SERVICES[name]["environment"]
        assert "@postgres:5432/" in environment["CRIBA_DATABASE_URL"]
        assert environment["CRIBA_REDIS_URL"].startswith("redis://redis:6379/")
        assert "localhost" not in environment["CRIBA_DATABASE_URL"]
        assert "127.0.0.1" not in environment["CRIBA_DATABASE_URL"]
        assert "localhost" not in environment["CRIBA_REDIS_URL"]
        assert "127.0.0.1" not in environment["CRIBA_REDIS_URL"]
        assert environment["CRIBA_MODEL_MODE"] == "fake"


def test_red_volumen_secreto_y_latido_del_worker() -> None:
    assert COMPOSE["networks"]["criba"]["name"] == "criba-net"
    assert COMPOSE["volumes"]["criba_pgdata"]["name"] == "criba_pgdata"
    assert COMPOSE["secrets"]["jwt_active"]["file"] == "./.secrets/jwt_active"
    assert SERVICES["api"]["secrets"] == ["jwt_active"]
    assert SERVICES["api"]["environment"]["CRIBA_JWT_SECRET_ACTIVE_FILE"] == "/run/secrets/jwt_active"
    assert SERVICES["worker"]["healthcheck"]["test"] == [
        "CMD", "python", "-m", "criba_intake.jobs.worker_health"
    ]
    worker = (ROOT / "src" / "criba_intake" / "jobs" / "worker.py").read_text(encoding="utf-8")
    health = (ROOT / "src" / "criba_intake" / "jobs" / "worker_health.py").read_text(encoding="utf-8")
    assert "criba:worker:latido" in worker
    assert "MAXIMUM_AGE_SECONDS = 30" in health
    assert "/health" not in health


def test_perfil_del_reto_construye_frontend_acotado() -> None:
    assert SERVICES["frontend"]["profiles"] == ["reto"]
    assert SERVICES["frontend"]["build"] == {
        "context": "./frontend",
        "dockerfile": "Dockerfile",
    }
    assert SERVICES["frontend"]["ports"] == ["127.0.0.1:3000:3000"]
    assert SERVICES["frontend"]["depends_on"]["api"] == {
        "condition": "service_healthy"
    }
    assert SERVICES["frontend"]["deploy"]["resources"]["limits"]["memory"] == "256M"
