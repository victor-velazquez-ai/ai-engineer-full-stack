"""Verificación acumulada FS1–FS9, FS10, FS11 y FS12."""

from __future__ import annotations

import asyncio
import ast
import hashlib
import importlib.metadata
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import psycopg
import pytest
import yaml
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient

from criba_intake.db import database_url
from criba_intake.main import app
from criba_intake.persistence.seeds import seed_with_new_session


ROOT = Path(__file__).resolve().parents[1]
PYTHON = os.environ.get("UV_PYTHON", sys.executable)
MODEL_KEY_PREFIX = "OPENAI_" + "API_KEY="
PINS = {
    "alembic": "1.20.1",
    "dramatiq": "2.2.1",
    "fastapi": "0.168.1",
    "httpx": "0.29.0",
    "openai": "3.69.1",
    "pgvector": "0.5.1",
    "psycopg": "3.3.10",
    "psycopg-binary": "3.3.10",
    "psycopg-pool": "3.3.4",
    "pydantic": "2.14.4",
    "PyJWT": "2.15.1",
    "python-multipart": "0.0.34",
    "redis": "8.2.1",
    "sqlalchemy": "2.1.10",
    "uvicorn": "0.57.0",
    "pytest": "9.2.0",
    "pytest-cov": "7.1.0",
}
FRONTEND_PINS = {
    "next": "16.5.2",
    "react": "19.3.1",
    "react-dom": "19.3.1",
    "typescript": "7.0.2",
    "@playwright/test": "1.65.1",
}


def check_pins() -> None:
    actual = {name: importlib.metadata.version(name) for name in PINS}
    assert actual == PINS, f"Pins distintos: {actual}"
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "embedded-postgres" not in project
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert "pgvector/pgvector:0.8.7-pg18-bookworm@sha256:38681dc6" in compose
    print("[ok] pins instalados y Compose fijado por digest")


def check_openapi() -> None:
    frozen = json.loads(
        (ROOT / "docs" / "fs1" / "contrato-openapi.json").read_text(encoding="utf-8")
    )
    current = app.openapi()
    # FS11 cambia a propósito HTTP Basic por un bearer. Sólo esa llave puede cambiar en las rutas de FS1.
    allowed_security = ({"HTTPBasic": []}, {"OAuth2PasswordBearer": []})
    for path, operations in frozen["paths"].items():
        now = current["paths"].get(path)
        assert now is not None and set(now) == set(operations), f"Ruta FS1 cambió: {path}"
        for method, operation in operations.items():
            before = {k: v for k, v in operation.items() if k != "security"}
            after = {k: v for k, v in now[method].items() if k != "security"}
            assert after == before, f"Ruta FS1 cambió: {method.upper()} {path}"
            if "security" in operation:
                assert now[method].get("security") in ([s] for s in allowed_security), (
                    f"Seguridad inesperada en {method.upper()} {path}"
                )
            else:
                assert "security" not in now[method], f"Ruta pública de FS1 ahora exige identidad: {method.upper()} {path}"
    for name, schema in frozen["components"]["schemas"].items():
        assert current["components"]["schemas"].get(name) == schema, f"Schema FS1 cambió: {name}"
    assert "/panel/postulaciones" in current["paths"]
    print("[ok] contrato OpenAPI de FS1 intacto (FS11 sólo cambia Basic por bearer) y rutas FS3 añadidas")


def check_frontend_pins() -> None:
    package = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    actual = package["dependencies"] | package["devDependencies"]
    assert {name: actual[name] for name in FRONTEND_PINS} == FRONTEND_PINS
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    root = lock["packages"][""]
    locked = root["dependencies"] | root["devDependencies"]
    assert {name: locked[name] for name in FRONTEND_PINS} == FRONTEND_PINS
    node = subprocess.run(["node", "--version"], check=True, capture_output=True, text=True).stdout.strip()
    npm = subprocess.run(["npm.cmd", "--version"], check=True, capture_output=True, text=True).stdout.strip()
    assert node == "v24.13.1", node
    assert npm == "11.8.0", npm
    print(f"[ok] frontend fijado: Node {node}, npm {npm}, Next {FRONTEND_PINS['next']}")


def check_synthetic_data() -> None:
    data_dir = ROOT / "data" / "fs1"
    gold = json.loads((data_dir / "gold.json").read_text(encoding="utf-8"))
    assert gold["label"].startswith("CV SINTÉTICO")
    assert {item["profile"]["full_name"] for item in gold["documents"].values()} == {
        "Diana Ortiz",
        "Maya Chen",
        "Omar Haddad",
    }
    for item in gold["documents"].values():
        assert item["profile"]["email"].endswith("@example.com")
        pdf = (data_dir / item["filename"]).read_bytes()
        assert b"CV SINT" in pdf and b"CASO FICTICIO" in pdf
    print("[ok] fixtures ficticios y rotulados")


def check_no_tracked_secrets() -> None:
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    )
    paths = [Path(raw.decode("utf-8")) for raw in result.stdout.split(b"\0") if raw]
    forbidden = [
        path
        for path in paths
        if path.name == ".env" or "clave" in path.name.lower() or path.parts[:1] == ("local",)
    ]
    assert not forbidden, f"Archivos sensibles versionados: {forbidden}"
    for relative in paths:
        path = ROOT / relative
        if path.suffix.lower() in {".pdf", ".png", ".webm"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not any(
            line.startswith(MODEL_KEY_PREFIX) and line.split("=", 1)[1].strip()
            for line in text.splitlines()
        )
    print("[ok] cero secretos versionados")


def _run_alembic(*arguments: str, capture: bool = False) -> str:
    output = io.StringIO()
    config = AlembicConfig(str(ROOT / "alembic.ini"), stdout=output)
    action, *action_arguments = arguments
    getattr(alembic_command, action)(config, *action_arguments)
    return output.getvalue() if capture else ""


def check_migration_chain() -> None:
    heads = _run_alembic("heads", capture=True)
    assert heads.count("(head)") == 1, heads
    _run_alembic("downgrade", "base")
    _run_alembic("upgrade", "head")
    current = _run_alembic("current", capture=True)
    assert "(head)" in current
    _run_alembic("downgrade", "-1")
    _run_alembic("upgrade", "head")
    _run_alembic("check")
    print("[ok] base vacía → head → downgrade → head; autogenerate limpio")


def _raw_database_url() -> str:
    return database_url().replace("postgresql+psycopg://", "postgresql://", 1)


def check_postgres_and_seed() -> None:
    with psycopg.connect(_raw_database_url()) as connection:
        server = connection.execute("SHOW server_version").fetchone()[0]
        vector = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()[0]
    assert server.startswith("18.7"), server
    assert vector == "0.8.7", vector
    asyncio.run(seed_with_new_session())
    with psycopg.connect(_raw_database_url()) as connection:
        counts = dict(
            connection.execute(
                """
                SELECT 'tenants', count(*) FROM tenants
                UNION ALL SELECT 'candidates', count(*) FROM candidates
                UNION ALL SELECT 'applications', count(*) FROM applications
                UNION ALL SELECT 'extractions', count(*) FROM extractions
                UNION ALL SELECT 'feedback', count(*) FROM extraction_feedback
                """
            ).fetchall()
        )
        totals = dict(
            connection.execute(
                "SELECT tenant_id, sum(cost_usd) FROM extractions GROUP BY tenant_id"
            ).fetchall()
        )
    assert counts == {
        "tenants": 2,
        "candidates": 3,
        "applications": 3,
        "extractions": 3,
        "feedback": 3,
    }
    assert {key: str(value) for key, value in totals.items()} == {
        "meridian-logistics": "0.00067100",
        "northstar-health": "0.00031600",
    }
    print(f"[ok] PostgreSQL {server}, pgvector {vector}, semillas y costos exactos")


def check_api_isolation() -> None:
    with TestClient(app) as client:
        sofia_token = client.post("/auth/login", json={"username": "sofia", "password": "sofia1234"}).json()["access_token"]
        marcus_token = client.post("/auth/login", json={"username": "marcus", "password": "marcus1234"}).json()["access_token"]
        sofia = client.get("/vacantes/vac-meridian-ops-001/candidatos", headers={"Authorization": f"Bearer {sofia_token}"})
        marcus = client.get("/vacantes/vac-meridian-ops-001/candidatos", headers={"Authorization": f"Bearer {marcus_token}"})
    assert sofia.status_code == 200
    assert [item["full_name"] for item in sofia.json()] == ["Diana Ortiz", "Maya Chen"]
    assert marcus.status_code == 404
    print("[ok] Sofia 200 y Marcus 404 con sesión por petición")


def run_tests() -> None:
    completed = pytest.main(
        [
            "-m",
            "not live and not data and not fs4_challenge and not fs11_challenge "
            "and not fs12_challenge",
            "-q",
            str(ROOT / "tests"),
        ]
    )
    if completed:
        raise SystemExit(completed)
    print("[ok] pruebas offline, Postgres y retos históricos")


def _copy_for_mutation(destination: Path) -> None:
    ignored = shutil.ignore_patterns(
        ".git",
        ".venv",
        ".cache",
        ".pytest_cache*",
        ".pytest_tmp*",
        "node_modules",
        ".next",
        "test-results",
        "playwright-report",
        "__pycache__",
        "*.pyc",
    )
    shutil.copytree(ROOT, destination, ignore=ignored)


def _replace_once(path: Path, before: str, after: str) -> None:
    original = path.read_text(encoding="utf-8")
    if original.count(before) != 1:
        raise AssertionError(f"Mutante no aplicable: {path.relative_to(path.parents[2])}")
    path.write_text(original.replace(before, after), encoding="utf-8")


def _apply_fs10_mutation(copy_root: Path, mutation: str) -> None:
    if mutation == "nombre-candidata":
        _replace_once(
            copy_root / "data" / "fs10" / "model-responses" / "extraction-diana.json",
            '"full_name": "Diana Ortiz"',
            '"full_name": "Dina Ortiz"',
        )
        return
    if mutation == "json-invalido-aceptado":
        _replace_once(
            copy_root / "tests" / "support" / "recorded_provider.py",
            '            raise ProviderBadResponse("respuesta grabada inválida") from exc\n',
            "            fallback = (self._responses_dir / \"extraction-diana.json\").read_text(encoding=\"utf-8\")\n"
            "            return CandidateProfile.model_validate_json(fallback)\n",
        )
        return
    if mutation == "proveedor-no-invocado":
        _replace_once(
            copy_root / "src" / "criba_intake" / "api" / "routes_cvs.py",
            "        profile = await provider.extract_profile(pdf)\n",
            "        profile = repository.gold_profile(record.sha256)\n",
        )
        return
    raise AssertionError(f"Mutante desconocido: {mutation}")


def _run_fs10_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    environment["CRIBA_MODEL_MODE"] = "fake"
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs10_challenge.py",
            "-q",
            "--tb=short",
            "--color=no",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def check_fs10_challenge() -> None:
    correct = _run_fs10_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS10] rojo: completa las dos pruebas del alumno")
        raise SystemExit(correct.returncode)

    mutations = ("nombre-candidata", "json-invalido-aceptado", "proveedor-no-invocado")
    for mutation in mutations:
        with tempfile.TemporaryDirectory(prefix=f"criba-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs10_mutation(copy_root, mutation)
            mutated = _run_fs10_challenge(copy_root)
        if mutated.returncode == 0:
            raise AssertionError(f"Las pruebas del alumno no mataron el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS10: código correcto verde y tres versiones rotas detectadas")


def _run_fs4_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs4_challenge.py",
            "-q",
            "--tb=short",
            "--color=no",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def _apply_fs4_mutation(copy_root: Path, mutation: str) -> None:
    checks = copy_root / "src" / "criba_intake" / "review_checks.py"
    if mutation == "sin-aislamiento":
        _replace_once(checks, '    "tenant-isolation",\n', "")
        return
    if mutation == "sin-secretos":
        _replace_once(checks, '    "no-secrets",\n', "")
        return
    if mutation == "descripcion-vacia":
        (copy_root / "docs" / "reto-fs4-pr.md").write_text("", encoding="utf-8")
        return
    raise AssertionError(f"Mutante FS4 desconocido: {mutation}")


def _run_fs5_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    environment["CRIBA_MODEL_MODE"] = "fake"
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs5_challenge.py",
            "-q",
            "--tb=short",
            "--color=no",
            "-p",
            "no:cacheprovider",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def _apply_fs5_mutation(copy_root: Path, mutation: str) -> None:
    if mutation == "llave-aleatoria":
        _replace_once(
            copy_root / "src" / "criba_intake" / "jobs" / "models.py",
            '    return hashlib.sha256(material).hexdigest()\n',
            '    return hashlib.sha256(material + os.urandom(16)).hexdigest()\n',
        )
        models = copy_root / "src" / "criba_intake" / "jobs" / "models.py"
        models.write_text(models.read_text(encoding="utf-8").replace("import hashlib\n", "import hashlib\nimport os\n"), encoding="utf-8")
        return
    if mutation == "reserva-no-atomica":
        _replace_once(
            copy_root / "src" / "criba_intake" / "jobs" / "store.py",
            "            existing_id = self._by_key.get(unique)\n",
            "            existing_id = None  # SIMULACIÓN: se perdió la reserva atómica\n",
        )
        return
    if mutation == "doble-envio":
        _replace_once(
            copy_root / "src" / "criba_intake" / "api" / "routes_jobs.py",
            "    if created:\n        broker.enqueue(reserved.id, proposed.cv_ids, principal.tenant_id)\n",
            "    if True:  # SIMULACIÓN: reenvía incluso el duplicado\n        broker.enqueue(reserved.id, proposed.cv_ids, principal.tenant_id)\n",
        )
        return
    raise AssertionError(f"Mutante FS5 desconocido: {mutation}")


def check_fs5_challenge() -> None:
    challenge = ROOT / "tests" / "challenge" / "test_fs5_challenge.py"
    source = challenge.read_text(encoding="utf-8")
    forbidden = ("pytest.skip", "assert True", "pass\n")
    if any(item in source for item in forbidden) or source.count("assert ") < 4:
        print("[reto FS5] rojo: prueba dos cargas, llave estable, una reserva y una invocación")
        raise SystemExit(1)
    required = ("idempotency_key", "broker.messages", "first", "second")
    if not all(item in source for item in required):
        print("[reto FS5] rojo: devolver sólo el mismo id no demuestra idempotencia")
        raise SystemExit(1)

    correct = _run_fs5_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS5] rojo: completa la prueba de idempotencia")
        raise SystemExit(correct.returncode)

    mutations = ("llave-aleatoria", "reserva-no-atomica", "doble-envio")
    for mutation in mutations:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs5-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs5_mutation(copy_root, mutation)
            mutated = _run_fs5_challenge(copy_root)
        if mutated.returncode == 0:
            raise AssertionError(f"El reto FS5 no detectó el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS5: llave, reserva atómica y un solo efecto verificados")


def _run_fs11_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    environment["CRIBA_MODEL_MODE"] = "fake"
    environment["CRIBA_REPOSITORY"] = "memory"
    return subprocess.run(
        [PYTHON, "-m", "pytest", "tests/challenge/test_fs11_challenge.py", "-q", "--tb=short", "--color=no", "-p", "no:cacheprovider"],
        cwd=cwd, env=environment, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )


def _apply_fs11_mutation(copy_root: Path, mutation: str) -> None:
    vacancies = copy_root / "src" / "criba_intake" / "api" / "routes_vacantes.py"
    panel = copy_root / "src" / "criba_intake" / "api" / "routes_panel.py"
    security = copy_root / "src" / "criba_intake" / "core" / "security.py"
    if mutation == "sin-tenant":
        _replace_once(vacancies, "repository.list_candidates(vacante_id, principal.tenant_id)", 'repository.list_candidates(vacante_id, "meridian-logistics")')
        return
    if mutation == "tenant-del-body":
        _replace_once(vacancies, "from fastapi import APIRouter, Depends, Path", "from fastapi import APIRouter, Depends, Path, Request")
        _replace_once(vacancies, "async def list_candidates_challenge(\n", "async def list_candidates_challenge(\n    request: Request,\n")
        _replace_once(vacancies, "repository.list_candidates(vacante_id, principal.tenant_id)", 'repository.list_candidates(vacante_id, str((await request.json()).get("tenant_id", principal.tenant_id)))')
        return
    if mutation == "sin-rol":
        _replace_once(panel, "    principal: WritePrincipalDependency,\n", "    principal: Annotated[RecruiterPrincipal, Depends(get_principal)],\n")
        return
    if mutation == "guardia-vacia":
        _replace_once(security, 'Security(get_principal, scopes=["profiles:write"])', "Security(get_principal, scopes=[])")
        return
    raise AssertionError(f"Mutante FS11 desconocido: {mutation}")


def check_fs11_challenge() -> None:
    challenge = ROOT / "tests" / "challenge" / "test_fs11_challenge.py"
    source = challenge.read_text(encoding="utf-8")
    forbidden = ("pytest.skip", "assert True", "pass\n")
    required = ("client", "sofia_auth", "marcus_auth", "read_only_auth", "/vacantes/", "/panel/", "tenant_id")
    if any(item in source for item in forbidden) or source.count("assert ") < 4 or not all(item in source for item in required):
        print("[reto FS11] rojo: prueba controles positivos, 404 entre tenants y 403 para solo_lectura")
        raise SystemExit(1)
    correct = _run_fs11_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS11] rojo: completa la prueba con rutas reales")
        raise SystemExit(correct.returncode)
    for mutation in ("sin-tenant", "tenant-del-body", "sin-rol", "guardia-vacia"):
        with tempfile.TemporaryDirectory(prefix=f"criba-fs11-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs11_mutation(copy_root, mutation)
            mutated = _run_fs11_challenge(copy_root)
        if mutated.returncode == 0:
            raise AssertionError(f"El reto FS11 no detectó el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS11: tenant y permiso de escritura fallan cerrados")


def _run_fs6_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/fs6_reto.py",
            "-q",
            "--tb=short",
            "--color=no",
            "-p",
            "no:cacheprovider",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def _write_compose(document: dict[str, object], path: Path) -> None:
    path.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def _apply_fs6_mutation(copy_root: Path, mutation: str) -> None:
    compose_path = copy_root / "compose.yaml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose["services"]
    if mutation == "servicio-ausente":
        services.pop("frontend", None)
    elif mutation == "construccion-falsa":
        services["frontend"]["build"] = {"context": "./frontend", "dockerfile": "Dockerfile"}
        (copy_root / "frontend" / "Dockerfile").write_text(
            "FROM busybox:1.37\nCMD [\"sh\"]\n", encoding="utf-8"
        )
    elif mutation == "sin-salud":
        services["frontend"].pop("healthcheck", None)
    elif mutation == "sin-dependencia":
        services["frontend"].pop("depends_on", None)
    elif mutation == "sin-puerto":
        services["frontend"].pop("ports", None)
    elif mutation == "sin-limite":
        services["frontend"].pop("deploy", None)
    else:
        raise AssertionError(f"Mutante FS6 desconocido: {mutation}")
    _write_compose(compose, compose_path)


def _run_fs7_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs7_challenge.py",
            "-q",
            "--tb=short",
            "--color=no",
            "-p",
            "no:cacheprovider",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def _apply_fs7_mutation(copy_root: Path, mutation: str) -> None:
    workflow = copy_root / ".github" / "workflows" / "ci.yml"
    if mutation == "job-ausente":
        document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
        document["jobs"].pop("eval")
        workflow.write_text(
            yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        return
    if mutation == "needs-sin-eval":
        _replace_once(workflow, "    needs: [tests, eval]\n", "    needs: [tests]\n")
        return
    if mutation == "umbral-reducido":
        _replace_once(workflow, "--min-field 0.95 --min-overall 0.98", "--min-field 0.50 --min-overall 0.50")
        return
    if mutation == "solo-un-caso":
        _replace_once(
            copy_root / "scripts" / "eval_fs7.py",
            "    for case in cases:\n",
            "    for case in cases[:1]:\n",
        )
        return
    if mutation == "regresivo-aceptado":
        _replace_once(
            copy_root / "scripts" / "eval_fs7.py",
            "    return 0 if passed else 1\n",
            "    return 0\n",
        )
        return
    if mutation == "cambio-comentado":
        _replace_once(
            workflow,
            "    needs: [tests, eval]\n",
            "    needs: [tests]\n    # eval se menciona, pero no bloquea build\n",
        )
        return
    raise AssertionError(f"Mutante FS7 desconocido: {mutation}")


def check_fs7_challenge() -> None:
    challenge = ROOT / "tests" / "challenge" / "test_fs7_challenge.py"
    source = challenge.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assertions = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
    required = (
        '"eval"',
        '"build"',
        "0.95",
        "0.98",
        "len(gold[\"cases\"]) == 20",
        "regresivo.txt",
        "campos bajo umbral",
    )
    if len(assertions) < 10 or not all(item in source for item in required):
        print("[reto FS7] rojo: verifica job, needs, umbrales, veinte casos y regresión")
        raise SystemExit(1)

    correct = _run_fs7_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS7] rojo: agrega eval como dependencia obligatoria de build")
        raise SystemExit(correct.returncode)

    diff = subprocess.run(
        ["git", "diff", "--unified=0", "fs7-final..HEAD", "--", ".github/workflows/ci.yml"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    added = [
        line[1:].strip()
        for line in diff.stdout.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    substantive = [line for line in added if line and not line.startswith("#")]
    if diff.returncode or not any("eval" in line for line in substantive):
        print("[reto FS7] rojo: la solución debe cambiar needs de forma sustantiva")
        raise SystemExit(1)

    mutations = (
        "job-ausente",
        "needs-sin-eval",
        "umbral-reducido",
        "solo-un-caso",
        "regresivo-aceptado",
        "cambio-comentado",
    )
    for mutation in mutations:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs7-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs7_mutation(copy_root, mutation)
            mutated = _run_fs7_challenge(copy_root)
        if mutated.returncode == 0:
            raise AssertionError(f"El reto FS7 no detectó el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS7: eval bloquea build, conserva umbrales y recorre veinte casos")


def _run_fs8_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs8_challenge.py",
            "-q",
            "--tb=short",
            "--color=no",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def _fs8_challenge_is_substantive(cwd: Path) -> bool:
    source = (cwd / "tests" / "challenge" / "test_fs8_challenge.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source)
    assertions = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
    trivial = any(
        isinstance(assertion.test, ast.Constant)
        or (
            isinstance(assertion.test, ast.Name)
            and assertion.test.id in {"True", "False", "None"}
        )
        for assertion in assertions
    )
    required = (
        "email_valid",
        "correo-invalido",
        "reto@example.com",
        "source_ref",
        "CHALLENGE_RULES",
        "quarantine",
    )
    return len(assertions) >= 8 and not trivial and all(item in source for item in required)


def _apply_fs8_mutation(copy_root: Path, mutation: str) -> None:
    rules = copy_root / "src" / "criba_intake" / "data_pipeline" / "rules.py"
    if mutation == "regla-ausente":
        _replace_once(
            rules,
            "CHALLENGE_RULES: tuple[QualityRule, ...] = (\n"
            "    REQUIRED_RULE,\n"
            "    EMAIL_RULE,\n",
            "CHALLENGE_RULES: tuple[QualityRule, ...] = (\n"
            "    REQUIRED_RULE,\n",
        )
    elif mutation == "invalido-aceptado":
        _replace_once(rules, "    predicate=_email_valid,\n", "    predicate=lambda record: True,\n")
    elif mutation == "sin-cuarentena":
        _replace_once(
            rules,
            '    return {"silver": silver, "quarantine": quarantine, "duplicates": duplicates}\n',
            '    return {"silver": silver, "quarantine": [], "duplicates": duplicates}\n',
        )
    elif mutation == "rechaza-example":
        _replace_once(
            rules,
            '    return bool(EMAIL_PATTERN.fullmatch(str(record.get("email", ""))))\n',
            '    email = str(record.get("email", ""))\n'
            '    return bool(EMAIL_PATTERN.fullmatch(email)) and not email.endswith("@example.com")\n',
        )
    elif mutation == "assert-true":
        challenge = copy_root / "tests" / "challenge" / "test_fs8_challenge.py"
        challenge.write_text("def test_vacio():\n    assert True\n", encoding="utf-8")
    else:
        raise AssertionError(f"Mutante FS8 desconocido: {mutation}")


def check_fs8_challenge() -> None:
    if not _fs8_challenge_is_substantive(ROOT):
        print("[reto FS8] rojo: prueba correo, cuarentena, linaje, conteo y example.com")
        raise SystemExit(1)
    rules_source = (
        ROOT / "src" / "criba_intake" / "data_pipeline" / "rules.py"
    ).read_text(encoding="utf-8")
    if "import duckdb" in rules_source:
        print("[reto FS8] rojo: las reglas del reto deben correr sin DuckDB")
        raise SystemExit(1)

    correct = _run_fs8_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS8] rojo: agrega email_valid y manda el inválido a cuarentena")
        raise SystemExit(correct.returncode)

    diff = subprocess.run(
        ["git", "diff", "--unified=0", "fs8-final..HEAD", "--", "src/criba_intake/data_pipeline/rules.py"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    added = [
        line[1:].strip()
        for line in diff.stdout.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    substantive = [line for line in added if line and not line.startswith("#")]
    if diff.returncode or not any("EMAIL_RULE" in line for line in substantive):
        print("[reto FS8] rojo: la solución debe cambiar la regla de correo de forma sustantiva")
        raise SystemExit(1)

    mutations = (
        "regla-ausente",
        "invalido-aceptado",
        "sin-cuarentena",
        "rechaza-example",
        "assert-true",
    )
    for mutation in mutations:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs8-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs8_mutation(copy_root, mutation)
            if mutation == "assert-true":
                survived = _fs8_challenge_is_substantive(copy_root)
            else:
                survived = _run_fs8_challenge(copy_root).returncode == 0
        if survived:
            raise AssertionError(f"El reto FS8 no detectó el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS8: correo inválido en cuarentena, example.com válido y linaje intacto")


# FS9 · AWS sin cuenta: todo es JSON local y biblioteca estándar. Nada aquí llama a AWS.
FS9_ACCOUNT = "111122223333"  # cuenta de ejemplo de la documentación de AWS
FS9_REGION = "us-east-1"
FS9_MODEL_REGIONS = ("us-east-1", "us-east-2", "us-west-2")  # destinos del perfil US de Bedrock
FS9_PROCESSES = ("api", "worker")
FS9_LESSONS = frozenset(
    {"aws-1-1", "aws-1-2", "aws-1-3", "aws-1-4", "aws-2-1", "aws-2-2", "aws-2-3"}
)
FS9_STATEMENT_KEYS = frozenset({"Sid", "Effect", "Action", "Resource"})
FS9_ACTION = re.compile(r"^[a-z0-9-]+:[A-Za-z]+$")
FS9_IAM_ACTION_IN_TEXT = re.compile(r"\b[a-z0-9-]+:[A-Z][A-Za-z]+\b")
FS9_DLQ_ARN = f"arn:aws:sqs:{FS9_REGION}:{FS9_ACCOUNT}:criba-intake-cvs-dlq"


def fs9_read_json(path: Path) -> object:
    """Lee JSON con decimales exactos: los precios no pasan por float."""
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def _fs9_list(value: object) -> list[object]:
    return value if isinstance(value, list) else [value]


def _fs9_has_wildcard(value: object) -> bool:
    return not isinstance(value, str) or "*" in value or "?" in value


def fs9_target_resources(item: dict) -> list[str]:
    """Un permiso objetivo nombra un recurso o una lista (el perfil de Bedrock y sus modelos)."""
    return [str(resource) for resource in _fs9_list(item.get("resource"))]


def fs9_approved_pairs(inventory: dict, process: str) -> set[tuple[str, str]]:
    return {
        (item["action"], resource)
        for item in inventory["processes"][process]["target"]
        for resource in fs9_target_resources(item)
    }


def _fs9_arn_error(resource: object) -> str | None:
    """Región y cuenta del ARN; los modelos fundacionales no llevan cuenta."""
    if not isinstance(resource, str) or not resource.startswith("arn:aws:"):
        return "recurso sin ARN exacto"
    parts = resource.split(":", 5)
    if len(parts) < 6:
        return "ARN incompleto"
    service, region, account, name = parts[2], parts[3], parts[4], parts[5]
    if service == "bedrock" and name.startswith("foundation-model/"):
        if region not in FS9_MODEL_REGIONS or account != "":
            return "un modelo fundacional va en una región del perfil US y con la cuenta vacía"
        return None
    if region not in {"", FS9_REGION} or account not in {"", FS9_ACCOUNT}:
        return f"el ARN sale de {FS9_REGION} o de la cuenta de ejemplo"
    if service == "secretsmanager" and not name.endswith("-??????"):
        return "un secreto se nombra con -?????? por su sufijo aleatorio, no con -* ni con el sufijo fijo"
    return None


def fs9_policy_pairs(policy: dict) -> set[tuple[str, str]]:
    return {
        (str(action), str(resource))
        for statement in policy.get("Statement", [])
        if isinstance(statement, dict)
        for action in _fs9_list(statement.get("Action", []))
        for resource in _fs9_list(statement.get("Resource", []))
    }


def fs9_policy_errors(policy: object, approved: set[tuple[str, str]], label: str) -> list[str]:
    """Compara el conjunto exacto acción/recurso contra el inventario aprobado."""
    if not isinstance(policy, dict):
        return [f"{label}: no es un objeto JSON"]
    errors: list[str] = []
    if policy.get("Version") != "2012-10-17":
        errors.append(f"{label}: Version debe ser 2012-10-17")
    statements = policy.get("Statement")
    if not isinstance(statements, list) or not statements:
        return [*errors, f"{label}: Statement debe ser una lista con permisos"]
    for index, statement in enumerate(statements, start=1):
        if not isinstance(statement, dict):
            errors.append(f"{label}: la declaración {index} no es un objeto")
            continue
        extra_keys = sorted(set(statement) - FS9_STATEMENT_KEYS)
        if extra_keys:
            errors.append(
                f"{label}: la declaración {index} usa {', '.join(extra_keys)}; "
                "sólo se aceptan Sid, Effect, Action y Resource"
            )
        if statement.get("Effect") != "Allow":
            errors.append(f"{label}: la declaración {index} no es Allow")
        if "Action" not in statement or "Resource" not in statement:
            errors.append(f"{label}: la declaración {index} necesita Action y Resource")
            continue
        for action in _fs9_list(statement["Action"]):
            if _fs9_has_wildcard(action):
                errors.append(f"{label}: comodín en acción: {action}")
        for resource in _fs9_list(statement["Resource"]):
            if resource == "*":
                errors.append(f"{label}: comodín en recurso: *")
    pairs = fs9_policy_pairs(policy)
    approved_actions = {action for action, _ in approved}
    missing = sorted(approved - pairs)
    missing_actions = {action for action, _ in missing}
    for action, resource in sorted(pairs - approved):
        if _fs9_has_wildcard(action) or resource == "*":
            continue
        if action not in approved_actions:
            errors.append(f"{label}: acción de más: {action} sobre {resource}")
        elif action in missing_actions:
            errors.append(f"{label}: acción correcta sobre recurso incorrecto: {action} sobre {resource}")
        else:
            errors.append(f"{label}: recurso de más: {action} sobre {resource}")
    for action, resource in missing:
        errors.append(f"{label}: falta permiso necesario: {action} sobre {resource}")
    return errors


def _fs9_one_sentence(text: object) -> bool:
    if not isinstance(text, str) or not text.strip().endswith("."):
        return False
    return len(re.findall(r"[.!?](?:\s|$)", text.strip())) == 1


def fs9_inventory_errors(inventory: object, root: Path | None = None) -> list[str]:
    """El inventario separa lo observado hoy del objetivo; nunca inventa un permiso usado."""
    label = "access-inventory.json"
    if not isinstance(inventory, dict):
        return [f"{label}: no es un objeto JSON"]
    errors: list[str] = []
    if inventory.get("account") != FS9_ACCOUNT:
        errors.append(f"{label}: la cuenta debe ser la de ejemplo {FS9_ACCOUNT}")
    if "ejemplo" not in str(inventory.get("account_note", "")).lower():
        errors.append(f"{label}: account_note debe decir que la cuenta es de ejemplo")
    if inventory.get("region") != FS9_REGION:
        errors.append(f"{label}: la región debe ser {FS9_REGION}")
    if "SIMULACIÓN" not in str(inventory.get("evidence", "")):
        errors.append(f"{label}: falta el rótulo SIMULACIÓN")
    processes = inventory.get("processes")
    if not isinstance(processes, dict) or set(processes) != set(FS9_PROCESSES):
        return [*errors, f"{label}: los procesos deben ser exactamente api y worker"]
    for name in FS9_PROCESSES:
        process = processes[name]
        where = f"{label}: {name}"
        if process.get("policy_file") != f"infra/{name}-policy.json":
            errors.append(f"{where}: policy_file debe ser infra/{name}-policy.json")
        observed = process.get("observed")
        if not isinstance(observed, list) or not observed:
            errors.append(f"{where}: falta observed")
            observed = []
        for item in observed:
            if not isinstance(item, dict) or "action" in item or FS9_IAM_ACTION_IN_TEXT.search(
                json.dumps(item, ensure_ascii=False)
            ):
                errors.append(f"{where}: observed no puede declarar permisos de AWS: {item}")
                continue
            for evidence in _fs9_list(item.get("evidence", [])):
                if root is not None and not (root / str(evidence)).is_file():
                    errors.append(f"{where}: evidencia inexistente: {evidence}")
        if process.get("aws_permissions_today") != []:
            errors.append(f"{where}: el código de FS8 no usa permisos de AWS; aws_permissions_today debe ser []")
        target = process.get("target")
        if not isinstance(target, list) or not target:
            errors.append(f"{where}: falta target")
            continue
        seen: set[tuple[object, object]] = set()
        for item in target:
            if not isinstance(item, dict):
                errors.append(f"{where}: cada permiso objetivo debe ser un objeto")
                continue
            action = item.get("action")
            if not isinstance(action, str) or not FS9_ACTION.fullmatch(action):
                errors.append(f"{where}: acción inválida o con comodín: {action}")
            resources = _fs9_list(item.get("resource"))
            if not resources:
                errors.append(f"{where}: {action} necesita al menos un recurso")
            for resource in resources:
                if (action, str(resource)) in seen:
                    errors.append(f"{where}: permiso repetido: {action} sobre {resource}")
                seen.add((action, str(resource)))
                problem = _fs9_arn_error(resource)
                if problem:
                    errors.append(f"{where}: {problem}: {resource}")
            if not _fs9_one_sentence(item.get("reason")):
                errors.append(f"{where}: {action} necesita una razón de una frase")
            if item.get("lesson") not in FS9_LESSONS:
                errors.append(f"{where}: {action} debe citar una lección aws-1-x o aws-2-x")
    return errors


FS9_DATE = "2026-12-16"
FS9_PRICE_UNITS = frozenset(
    {
        "hora",
        "vCPU-segundo",
        "GB-segundo",
        "GB-mes",
        "GB",
        "1,000 solicitudes",
        "millón de solicitudes",
        "10,000 llamadas",
        "secreto-mes",
        "alarma-mes",
        "presupuesto-mes",
        "millón de tókenes",
    }
)
FS9_UNIT_FAMILIES = ("hora", "GB-mes", "solicitud", "tóken")
_FS9_FARGATE = "https://aws.amazon.com/fargate/pricing/"
_FS9_S3 = "https://aws.amazon.com/s3/pricing/"
_FS9_SQS = "https://aws.amazon.com/sqs/pricing/"
_FS9_SECRETS = "https://aws.amazon.com/secrets-manager/pricing/"
_FS9_CLOUDWATCH = "https://aws.amazon.com/cloudwatch/pricing/"
_FS9_BEDROCK = "https://aws.amazon.com/bedrock/pricing/"
# Tarifas unitarias verificadas del ledger del curso (us-east-1, 16-dic-2026). Lo demás es ejemplo docente.
# Bedrock: Claude Sonnet 5.5, US East (N. Virginia), inferencia entre regiones Geo/In-Region.
FS9_LEDGER_PRICES = (
    (_FS9_FARGATE, "vCPU-segundo", Decimal("0.000011244")),
    (_FS9_FARGATE, "GB-segundo", Decimal("0.000001235")),
    ("https://aws.amazon.com/ecr/pricing/", "GB-mes", Decimal("0.10")),
    (_FS9_S3, "GB-mes", Decimal("0.023")),
    (_FS9_S3, "1,000 solicitudes", Decimal("0.005")),
    (_FS9_S3, "1,000 solicitudes", Decimal("0.0004")),
    (_FS9_SQS, "millón de solicitudes", Decimal("0")),
    (_FS9_SQS, "millón de solicitudes", Decimal("0.40")),
    (_FS9_SECRETS, "secreto-mes", Decimal("0.40")),
    (_FS9_SECRETS, "10,000 llamadas", Decimal("0.05")),
    (_FS9_CLOUDWATCH, "GB", Decimal("0.50")),
    (_FS9_CLOUDWATCH, "alarma-mes", Decimal("0.10")),
    ("https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/", "presupuesto-mes", Decimal("0")),
    (_FS9_BEDROCK, "millón de tókenes", Decimal("2.20")),
    (_FS9_BEDROCK, "millón de tókenes", Decimal("11.00")),
)
# Claude en Bedrock se factura por AWS Marketplace, bajo el proveedor del modelo y no bajo
# Amazon Bedrock: un presupuesto filtrado por servicio no lo vería.
FS9_BUDGET_FILTERS = frozenset(
    {"CostFilters", "FilterExpression", "cost_filters", "filters", "filter", "service", "services"}
)
FS9_WHOLE_ACCOUNT = (
    "el presupuesto cubre toda la cuenta, sin filtro por servicio: Claude en Bedrock "
    "se factura por AWS Marketplace bajo el proveedor del modelo"
)
FS9_TEMPLATE_TYPES = {
    "AWS::IAM::Role": 2,
    "AWS::SQS::Queue": 2,
    "AWS::S3::Bucket": 1,
    "AWS::CloudWatch::Alarm": 1,
    "AWS::Budgets::Budget": 1,
}
FS9_ROLES = {"ApiTaskRole": "api", "WorkerTaskRole": "worker"}
FS9_CENT = Decimal("0.01")


def _fs9_number(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        return None
    return Decimal(value)


def _fs9_strings(value: object):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _fs9_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _fs9_strings(item)
    elif isinstance(value, str):
        yield value


def fs9_formula(formula: str, values: dict[str, Decimal]) -> Decimal:
    """Evalúa una fórmula de supuestos: sólo nombres, números y + - * /."""

    def walk(node: ast.AST) -> Decimal:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            return left / right
        if isinstance(node, ast.Constant) and _fs9_number(node.value) is not None:
            return Decimal(node.value)
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise ValueError(f"supuesto desconocido: {node.id}")
            return values[node.id]
        raise ValueError("fórmula no permitida")

    return walk(ast.parse(formula, mode="eval"))


def fs9_cost_plan_errors(plan: object) -> list[str]:
    """Región, fecha, supuestos con unidades, fuentes o ejemplo docente, y total que cuadra."""
    label = "cost-plan.json"
    if not isinstance(plan, dict):
        return [f"{label}: no es un objeto JSON"]
    errors: list[str] = []
    if plan.get("region") != FS9_REGION:
        errors.append(f"{label}: la región debe ser {FS9_REGION}")
    if plan.get("consulted_on") != FS9_DATE:
        errors.append(f"{label}: la fecha de consulta debe ser {FS9_DATE}")
    if plan.get("currency") != "USD":
        errors.append(f"{label}: la moneda debe ser USD")
    if "SIMULACIÓN" not in str(plan.get("evidence", "")):
        errors.append(f"{label}: falta el rótulo SIMULACIÓN")
    if any("ahorr" in text.lower() or "saving" in text.lower() for text in _fs9_strings(plan)):
        errors.append(f"{label}: ningún campo promete ahorro")
    if not plan.get("excluded"):
        errors.append(f"{label}: lista lo que el plan no incluye en excluded")

    values: dict[str, Decimal] = {}
    assumptions = plan.get("assumptions")
    if not isinstance(assumptions, list) or not assumptions:
        errors.append(f"{label}: faltan los supuestos")
        assumptions = []
    for item in assumptions:
        name = item.get("id") if isinstance(item, dict) else None
        value = _fs9_number(item.get("value")) if isinstance(item, dict) else None
        if not isinstance(name, str) or value is None or value < 0 or name in values:
            errors.append(f"{label}: supuesto inválido o repetido: {item}")
            continue
        if not str(item.get("unit", "")).strip() or not str(item.get("description", "")).strip():
            errors.append(f"{label}: el supuesto {name} necesita unidad y descripción")
        values[name] = value
    units = " ".join(str(item.get("unit", "")) for item in assumptions if isinstance(item, dict))
    for family in FS9_UNIT_FAMILIES:
        if family not in units:
            errors.append(f"{label}: falta un supuesto con unidad {family}")

    lines = plan.get("lines")
    if not isinstance(lines, list) or not lines:
        return [*errors, f"{label}: faltan las líneas de costo"]
    total = Decimal("0")
    seen: set[object] = set()
    for line in lines:
        if not isinstance(line, dict):
            errors.append(f"{label}: cada línea debe ser un objeto")
            continue
        name = line.get("id")
        where = f"{label}: {name}"
        if name in seen:
            errors.append(f"{where}: línea repetida")
        seen.add(name)
        unit = line.get("unit")
        if unit not in FS9_PRICE_UNITS:
            errors.append(f"{where}: unidad de cobro desconocida: {unit}")
        quantity = _fs9_number(line.get("quantity"))
        price = _fs9_number(line.get("unit_price_usd"))
        subtotal = _fs9_number(line.get("subtotal_usd"))
        if quantity is None or price is None or subtotal is None or quantity < 0 or price < 0:
            errors.append(f"{where}: cantidad, precio y subtotal deben ser números")
            continue
        try:
            expected_quantity = fs9_formula(str(line.get("formula", "")), values)
        except (SyntaxError, ValueError, ArithmeticError) as exc:
            errors.append(f"{where}: fórmula inválida: {exc}")
        else:
            if expected_quantity != quantity:
                errors.append(
                    f"{where}: la cantidad no sale de sus supuestos: {line.get('formula')} = {expected_quantity}, no {quantity}"
                )
        expected_subtotal = (quantity * price).quantize(FS9_CENT, rounding=ROUND_HALF_UP)
        if subtotal != expected_subtotal:
            errors.append(f"{where}: el subtotal debe ser {expected_subtotal}, no {subtotal}")
        total += subtotal
        source = line.get("price_source")
        if (
            not isinstance(source, dict)
            or not str(source.get("url", "")).startswith("https://aws.amazon.com/")
            or source.get("region") != FS9_REGION
            or source.get("consulted_on") != FS9_DATE
        ):
            errors.append(f"{where}: el precio necesita URL oficial, región {FS9_REGION} y fecha {FS9_DATE}")
            continue
        example = line.get("ejemplo_docente")
        if example is False:
            if not any(
                (source["url"], unit, price) == (url, ledger_unit, ledger_price)
                for url, ledger_unit, ledger_price in FS9_LEDGER_PRICES
            ):
                errors.append(f"{where}: precio sin fuente verificada en el ledger; márcalo ejemplo_docente")
        elif example is True:
            if not str(line.get("note", "")).strip():
                errors.append(f"{where}: un ejemplo docente necesita una nota que lo explique")
        else:
            errors.append(f"{where}: ejemplo_docente debe ser true o false")
    declared = _fs9_number(plan.get("total_monthly_usd"))
    if declared != total:
        errors.append(f"{label}: el total no cuadra: los subtotales suman {total}, el plan dice {declared}")
    return errors


def _fs9_resources(template: object) -> dict[str, dict]:
    resources = template.get("Resources") if isinstance(template, dict) else None
    if not isinstance(resources, dict):
        return {}
    return {name: item for name, item in resources.items() if isinstance(item, dict)}


def _fs9_props(template: object, name: str) -> dict:
    properties = _fs9_resources(template).get(name, {}).get("Properties")
    return properties if isinstance(properties, dict) else {}


def _fs9_of_type(template: object, kind: str) -> dict[str, dict]:
    return {
        name: item.get("Properties") if isinstance(item.get("Properties"), dict) else {}
        for name, item in _fs9_resources(template).items()
        if item.get("Type") == kind
    }


def _fs9_dead_letter_name(template: object) -> object:
    for properties in _fs9_of_type(template, "AWS::SQS::Queue").values():
        redrive = properties.get("RedrivePolicy")
        target = redrive.get("deadLetterTargetArn") if isinstance(redrive, dict) else None
        reference = target.get("Fn::GetAtt") if isinstance(target, dict) else None
        if isinstance(reference, list) and len(reference) == 2:
            return _fs9_props(template, str(reference[0])).get("QueueName")
    return None


def _fs9_role_policy(template: object, logical_id: str) -> object:
    policies = _fs9_props(template, logical_id).get("Policies")
    if not isinstance(policies, list) or len(policies) != 1 or not isinstance(policies[0], dict):
        return None
    return policies[0].get("PolicyDocument")


def fs9_template_errors(template: object, inventory: dict) -> list[str]:
    """Plantilla mínima, no desplegada: forma exacta y políticas aprobadas."""
    label = "template.json"
    if not isinstance(template, dict):
        return [f"{label}: no es un objeto JSON"]
    errors: list[str] = []
    if set(template) != {"AWSTemplateFormatVersion", "Description", "Resources"}:
        errors.append(f"{label}: sólo lleva AWSTemplateFormatVersion, Description y Resources")
    if template.get("AWSTemplateFormatVersion") != "2010-09-09":
        errors.append(f"{label}: AWSTemplateFormatVersion debe ser 2010-09-09")
    if "no desplegada" not in str(template.get("Description", "")).lower():
        errors.append(f"{label}: la Description debe decir que está no desplegada")
    resources = _fs9_resources(template)
    if not resources:
        return [*errors, f"{label}: faltan Resources"]
    counts: dict[str, int] = {}
    for item in resources.values():
        kind = str(item.get("Type"))
        counts[kind] = counts.get(kind, 0) + 1
        if kind not in FS9_TEMPLATE_TYPES:
            errors.append(f"{label}: recurso fuera de la plantilla mínima: {kind}")
    if {kind: counts.get(kind, 0) for kind in FS9_TEMPLATE_TYPES} != FS9_TEMPLATE_TYPES:
        errors.append(
            f"{label}: se esperan dos roles, cola y cola de fallidos, un bucket, una alarma y un presupuesto"
        )

    arns = [
        resource
        for process in inventory["processes"].values()
        for item in process["target"]
        for resource in fs9_target_resources(item)
    ]
    buckets = {arn.split(":::", 1)[1].split("/", 1)[0] for arn in arns if arn.startswith("arn:aws:s3:::")}
    queues = {arn.rsplit(":", 1)[1] for arn in arns if arn.startswith("arn:aws:sqs:")}
    for properties in _fs9_of_type(template, "AWS::S3::Bucket").values():
        if properties.get("BucketName") not in buckets:
            errors.append(f"{label}: el bucket no es el del inventario")
        block = properties.get("PublicAccessBlockConfiguration")
        flags = ("BlockPublicAcls", "BlockPublicPolicy", "IgnorePublicAcls", "RestrictPublicBuckets")
        if not isinstance(block, dict) or not all(block.get(flag) is True for flag in flags):
            errors.append(f"{label}: el bucket debe bloquear todo acceso público")
        if not properties.get("BucketEncryption"):
            errors.append(f"{label}: el bucket debe declarar su cifrado")

    main_queues = {
        name: properties
        for name, properties in _fs9_of_type(template, "AWS::SQS::Queue").items()
        if "RedrivePolicy" in properties
    }
    if len(main_queues) != 1:
        errors.append(f"{label}: una sola cola con RedrivePolicy hacia la cola de fallidos")
    for name, properties in main_queues.items():
        redrive = properties["RedrivePolicy"] if isinstance(properties["RedrivePolicy"], dict) else {}
        reference = redrive.get("deadLetterTargetArn")
        attribute = reference.get("Fn::GetAtt") if isinstance(reference, dict) else None
        dead_letter = attribute[0] if isinstance(attribute, list) and attribute else None
        if (
            dead_letter == name
            or resources.get(str(dead_letter), {}).get("Type") != "AWS::SQS::Queue"
            or reference != {"Fn::GetAtt": [dead_letter, "Arn"]}
        ):
            errors.append(f"{label}: RedrivePolicy debe apuntar a la otra cola con Fn::GetAtt")
        receives = _fs9_number(redrive.get("maxReceiveCount"))
        if receives is None or receives < 1:
            errors.append(f"{label}: maxReceiveCount debe ser un entero positivo")
        if properties.get("QueueName") not in queues:
            errors.append(f"{label}: la cola principal no es la del inventario")
        visibility = _fs9_number(properties.get("VisibilityTimeout"))
        if visibility is None or not 0 <= visibility <= 43200:
            errors.append(f"{label}: VisibilityTimeout debe estar entre 0 y 43,200 segundos")

    roles = _fs9_of_type(template, "AWS::IAM::Role")
    if set(roles) != set(FS9_ROLES):
        errors.append(f"{label}: los roles deben ser ApiTaskRole y WorkerTaskRole")
    for logical_id, process in FS9_ROLES.items():
        properties = roles.get(logical_id)
        if properties is None:
            continue
        trust = json.dumps(properties.get("AssumeRolePolicyDocument", {}))
        if '"ecs-tasks.amazonaws.com"' not in trust or '"sts:AssumeRole"' not in trust:
            errors.append(f"{label}: {logical_id} debe confiar sólo en ecs-tasks.amazonaws.com")
        if "ManagedPolicyArns" in properties:
            errors.append(f"{label}: {logical_id} no usa ManagedPolicyArns; su política va escrita")
        document = _fs9_role_policy(template, logical_id)
        if document is None:
            errors.append(f"{label}: {logical_id} necesita exactamente una política")
            continue
        errors += fs9_policy_errors(
            document, fs9_approved_pairs(inventory, process), f"{label} {logical_id}"
        )

    dead_letter_name = _fs9_dead_letter_name(template)
    for properties in _fs9_of_type(template, "AWS::CloudWatch::Alarm").values():
        dimensions = properties.get("Dimensions")
        if properties.get("Namespace") != "AWS/SQS" or dimensions != [
            {"Name": "QueueName", "Value": dead_letter_name}
        ]:
            errors.append(f"{label}: la alarma vigila la cola de fallidos")
    for properties in _fs9_of_type(template, "AWS::Budgets::Budget").values():
        budget = properties.get("Budget") if isinstance(properties.get("Budget"), dict) else {}
        limit = budget.get("BudgetLimit") if isinstance(budget.get("BudgetLimit"), dict) else {}
        if budget.get("BudgetType") != "COST" or budget.get("TimeUnit") != "MONTHLY" or limit.get("Unit") != "USD":
            errors.append(f"{label}: el presupuesto es de costo, mensual y en USD")
        if set(budget) & FS9_BUDGET_FILTERS:
            errors.append(f"{label}: {FS9_WHOLE_ACCOUNT}")
        if not properties.get("NotificationsWithSubscribers"):
            errors.append(f"{label}: el presupuesto necesita avisos con suscriptor")
    return errors


def fs9_template_file_errors(template: object, policies: dict[str, object]) -> list[str]:
    """La plantilla lleva exactamente las políticas de infra/."""
    errors: list[str] = []
    for logical_id, process in FS9_ROLES.items():
        if _fs9_role_policy(template, logical_id) != policies.get(process):
            errors.append(
                f"template.json: la política de {logical_id} no coincide con infra/{process}-policy.json"
            )
    return errors


def _fs9_template_budget(template: object) -> dict[str, object]:
    for properties in _fs9_of_type(template, "AWS::Budgets::Budget").values():
        budget = properties.get("Budget") if isinstance(properties.get("Budget"), dict) else {}
        limit = budget.get("BudgetLimit") if isinstance(budget.get("BudgetLimit"), dict) else {}
        notifications = set()
        for item in properties.get("NotificationsWithSubscribers") or []:
            notification = item.get("Notification", {}) if isinstance(item, dict) else {}
            notifications.add(
                (notification.get("NotificationType"), _fs9_number(notification.get("Threshold")))
            )
        return {
            "name": budget.get("BudgetName"),
            "limit": _fs9_number(limit.get("Amount")),
            "notifications": notifications,
        }
    return {}


def _fs9_template_alarm(template: object) -> dict[str, object]:
    for properties in _fs9_of_type(template, "AWS::CloudWatch::Alarm").values():
        return {
            "name": properties.get("AlarmName"),
            "namespace": properties.get("Namespace"),
            "metric": properties.get("MetricName"),
            "queue": _fs9_dead_letter_name(template),
            "statistic": properties.get("Statistic"),
            "period_seconds": _fs9_number(properties.get("Period")),
            "evaluation_periods": _fs9_number(properties.get("EvaluationPeriods")),
            "threshold": _fs9_number(properties.get("Threshold")),
            "comparison": properties.get("ComparisonOperator"),
        }
    return {}


def fs9_cost_controls_errors(plan: object, template: object) -> list[str]:
    """Presupuesto y alarma antes del primer despliegue, iguales a los de la plantilla."""
    label = "cost-plan.json"
    if not isinstance(plan, dict):
        return [f"{label}: no es un objeto JSON"]
    errors: list[str] = []
    total = _fs9_number(plan.get("total_monthly_usd"))
    budget = plan.get("budget")
    if not isinstance(budget, dict) or not budget:
        errors.append(f"{label}: falta el presupuesto")
    else:
        limit = _fs9_number(budget.get("limit_usd"))
        if limit is None or limit <= 0:
            errors.append(f"{label}: el presupuesto necesita limit_usd positivo")
        elif total is not None and limit < total:
            errors.append(f"{label}: el presupuesto (US${limit}) queda debajo del total estimado (US${total})")
        if budget.get("type") != "COST" or budget.get("period") != "MONTHLY":
            errors.append(f"{label}: el presupuesto es de costo (COST) y mensual (MONTHLY)")
        if set(budget) & FS9_BUDGET_FILTERS:
            errors.append(f"{label}: {FS9_WHOLE_ACCOUNT}")
        notifications = budget.get("notifications")
        if not isinstance(notifications, list) or not notifications:
            errors.append(f"{label}: el presupuesto necesita avisos")
            notifications = []
        pairs = set()
        for item in notifications:
            kind = item.get("type") if isinstance(item, dict) else None
            threshold = _fs9_number(item.get("threshold_percent")) if isinstance(item, dict) else None
            if kind not in {"ACTUAL", "FORECASTED"} or threshold is None or not 0 < threshold <= 100:
                errors.append(f"{label}: aviso inválido: {item}")
                continue
            if not str(item.get("subscriber", "")).endswith("@example.com"):
                errors.append(f"{label}: el suscriptor del aviso debe ser ficticio (@example.com)")
            if kind == "ACTUAL" and limit and total is not None and limit * threshold / 100 <= total:
                errors.append(
                    f"{label}: el aviso real del {threshold} % (US${limit * threshold / 100}) "
                    f"salta con el gasto estimado (US${total}); sube el límite"
                )
            pairs.add((kind, threshold))
        if notifications and "ACTUAL" not in {kind for kind, _ in pairs}:
            errors.append(f"{label}: el presupuesto necesita un aviso por gasto real (ACTUAL)")
        expected = _fs9_template_budget(template)
        if expected and (
            budget.get("name") != expected["name"]
            or limit != expected["limit"]
            or pairs != expected["notifications"]
        ):
            errors.append(f"{label}: el presupuesto no coincide con MonthlyBudget de template.json")
    alarm = plan.get("alarm")
    if not isinstance(alarm, dict) or not alarm:
        errors.append(f"{label}: falta la alarma")
    else:
        threshold = _fs9_number(alarm.get("threshold"))
        if alarm.get("namespace") != "AWS/SQS" or alarm.get("metric") != "ApproximateNumberOfMessagesVisible":
            errors.append(f"{label}: la alarma mide mensajes visibles en SQS")
        if threshold is None or threshold < 1:
            errors.append(f"{label}: el umbral de la alarma debe ser al menos un mensaje")
        if alarm.get("queue") != _fs9_dead_letter_name(template):
            errors.append(f"{label}: la alarma vigila la cola de fallidos")
        numeric = {"period_seconds", "evaluation_periods", "threshold"}
        expected = _fs9_template_alarm(template)
        if expected and {
            key: _fs9_number(alarm.get(key)) if key in numeric else alarm.get(key) for key in expected
        } != expected:
            errors.append(f"{label}: la alarma no coincide con DeadLetterAlarm de template.json")
    return errors


def _fs9_documents(root: Path, names: tuple[str, ...]) -> tuple[dict[str, object], list[str]]:
    documents: dict[str, object] = {}
    errors: list[str] = []
    for name in names:
        path = root / "infra" / name
        try:
            documents[name] = fs9_read_json(path)
        except FileNotFoundError:
            errors.append(f"falta infra/{name}")
        except json.JSONDecodeError as exc:
            errors.append(f"{name}: JSON inválido: {exc}")
    return documents, errors


def fs9_errors(root: Path) -> list[str]:
    """Todo el verificador FS9 sobre una raíz: la real o una copia mutante."""
    documents, errors = _fs9_documents(
        root,
        (
            "access-inventory.json",
            "api-policy.json",
            "worker-policy.json",
            "cost-plan.json",
            "template.json",
        ),
    )
    if errors:
        return errors
    inventory = documents["access-inventory.json"]
    errors = fs9_inventory_errors(inventory, root)
    if errors:
        return errors  # sin inventario aprobado no hay contra qué comparar
    policies = {process: documents[f"{process}-policy.json"] for process in FS9_PROCESSES}
    for process, policy in policies.items():
        errors += fs9_policy_errors(
            policy, fs9_approved_pairs(inventory, process), f"{process}-policy.json"
        )
    plan, template = documents["cost-plan.json"], documents["template.json"]
    errors += fs9_cost_plan_errors(plan)
    errors += fs9_cost_controls_errors(plan, template)
    errors += fs9_template_errors(template, inventory)
    errors += fs9_template_file_errors(template, policies)
    return errors


def _fs9_report(root: Path) -> None:
    infra = root / "infra"
    inventory = fs9_read_json(infra / "access-inventory.json")
    counts = ", ".join(
        f"{process} {len(inventory['processes'][process]['target'])}" for process in FS9_PROCESSES
    )
    print(f"[ok] inventario aprobado: permisos objetivo {counts}; observed sin AWS")
    for process in FS9_PROCESSES:
        print(f"[ok] {process}-policy.json: conjunto exacto acción/recurso, sin comodines")
    plan = fs9_read_json(infra / "cost-plan.json")
    examples = sum(1 for line in plan["lines"] if line["ejemplo_docente"])
    print(
        f"[ok] cost-plan.json: {plan['region']}, {plan['consulted_on']}, {len(plan['lines'])} líneas "
        f"({len(plan['lines']) - examples} con fuente, {examples} ejemplo docente), "
        f"total US${plan['total_monthly_usd']} al mes"
    )
    print(
        f"[ok] presupuesto US${plan['budget']['limit_usd']} con avisos y alarma de {plan['alarm']['queue']}"
    )
    template = fs9_read_json(infra / "template.json")
    print(
        f"[ok] template.json: {len(template['Resources'])} recursos, no desplegada, "
        "políticas iguales a infra/"
    )


def _run_fs9_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs9_challenge.py",
            "-q",
            "--tb=short",
            "--color=no",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            "--noconftest",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def _fs9_challenge_is_substantive(cwd: Path) -> bool:
    source = (cwd / "tests" / "challenge" / "test_fs9_challenge.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    assertions = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
    trivial = any(
        isinstance(assertion.test, ast.Constant)
        or (
            isinstance(assertion.test, ast.Name)
            and assertion.test.id in {"True", "False", "None"}
        )
        for assertion in assertions
    )
    required = (
        "worker-policy.json",
        "access-inventory.json",
        "sqs:DeleteMessage",
        "cost-plan.json",
        "template.json",
        '"budget"',
        '"alarm"',
    )
    forbidden = ("pytest.skip", "pytest.xfail")
    return (
        len(assertions) >= 12
        and not trivial
        and all(item in source for item in required)
        and not any(item in source for item in forbidden)
    )


def _fs9_rewrite_json(path: Path, change) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fs9_statement_with(policy: dict, action: str) -> dict:
    for statement in policy["Statement"]:
        if action in _fs9_list(statement.get("Action")):
            return statement
    raise AssertionError(f"Mutante FS9 no aplicable: falta {action}")


def _apply_fs9_mutation(copy_root: Path, mutation: str) -> None:
    worker = copy_root / "infra" / "worker-policy.json"

    def wildcard_action(policy: dict) -> None:
        _fs9_statement_with(policy, "sqs:ReceiveMessage")["Action"] = "*"

    def extra_action(policy: dict) -> None:
        statement = _fs9_statement_with(policy, "s3:GetObject")
        statement["Action"] = [*_fs9_list(statement["Action"]), "s3:DeleteObject"]

    def extra_resource(policy: dict) -> None:
        statement = _fs9_statement_with(policy, "sqs:ReceiveMessage")
        statement["Resource"] = [*_fs9_list(statement["Resource"]), FS9_DLQ_ARN]

    def missing_permission(policy: dict) -> None:
        statement = _fs9_statement_with(policy, "sqs:DeleteMessage")
        statement["Action"] = [
            action for action in _fs9_list(statement["Action"]) if action != "sqs:DeleteMessage"
        ]

    def wrong_resource(policy: dict) -> None:
        statement = _fs9_statement_with(policy, "s3:GetObject")
        objects = str(_fs9_list(statement["Resource"])[0])
        statement["Resource"] = objects.split("/", 1)[0]  # el bucket, no sus objetos

    policy_mutations = {
        "accion-comodin": wildcard_action,
        "accion-adicional": extra_action,
        "recurso-adicional": extra_resource,
        "permiso-ausente": missing_permission,
        "recurso-incorrecto": wrong_resource,
    }
    if mutation in policy_mutations:
        _fs9_rewrite_json(worker, policy_mutations[mutation])
        return

    def without(key: str):
        def change(plan: dict) -> None:
            if key not in plan:
                raise AssertionError(f"Mutante FS9 no aplicable: falta {key}")
            del plan[key]

        return change

    def empty_controls(plan: dict) -> None:
        plan["budget"] = {}  # cambio vacío: la llave existe, el control no
        plan["alarm"] = {}

    plan_mutations = {
        "sin-presupuesto": without("budget"),
        "sin-alarma": without("alarm"),
        "cambio-vacio": empty_controls,
    }
    if mutation in plan_mutations:
        _fs9_rewrite_json(copy_root / "infra" / "cost-plan.json", plan_mutations[mutation])
        return
    if mutation == "assert-true":
        challenge = copy_root / "tests" / "challenge" / "test_fs9_challenge.py"
        challenge.write_text("def test_vacio():\n    assert True\n", encoding="utf-8")
        return
    raise AssertionError(f"Mutante FS9 desconocido: {mutation}")


FS9_MUTATIONS = (
    "accion-comodin",
    "accion-adicional",
    "recurso-adicional",
    "permiso-ausente",
    "recurso-incorrecto",
    "sin-presupuesto",
    "sin-alarma",
    "cambio-vacio",
    "assert-true",
)


def _fs9_inventory_unchanged() -> bool | None:
    """El reto no se resuelve editando el inventario aprobado. None si falta el tag."""
    tag = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "fs9-final^{commit}"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if tag.returncode:
        return None
    diff = subprocess.run(
        ["git", "diff", "--quiet", "fs9-final", "--", "infra/access-inventory.json"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    return diff.returncode == 0


def check_fs9_challenge() -> None:
    if not _fs9_challenge_is_substantive(ROOT):
        print("[reto FS9] rojo: la prueba del reto debe comparar política, inventario, plan y plantilla")
        raise SystemExit(1)
    errors = fs9_errors(ROOT)
    if errors:
        for error in errors:
            print(f"[rojo] {error}")
        print("[reto FS9] rojo: repara la política mínima del trabajador y el plan de costos")
        raise SystemExit(1)
    _fs9_report(ROOT)

    unchanged = _fs9_inventory_unchanged()
    if unchanged is False:
        print("[reto FS9] rojo: el inventario aprobado no se edita; corrige la política y el plan")
        raise SystemExit(1)
    if unchanged is None:
        print("[aviso] sin tag fs9-final: no comparo el inventario con el aprobado")

    correct = _run_fs9_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS9] rojo: las pruebas del reto siguen en rojo")
        raise SystemExit(correct.returncode)
    print("[ok] pruebas del reto FS9 en verde")

    for mutation in FS9_MUTATIONS:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs9-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs9_mutation(copy_root, mutation)
            if mutation == "assert-true":
                by_verifier = by_tests = not _fs9_challenge_is_substantive(copy_root)
            else:
                by_verifier = bool(fs9_errors(copy_root))
                by_tests = _run_fs9_challenge(copy_root).returncode != 0
        if not (by_verifier and by_tests):
            raise AssertionError(
                f"El reto FS9 no detectó el mutante: {mutation} "
                f"(verificador={by_verifier}, pruebas={by_tests})"
            )
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS9: políticas exactas, plan con presupuesto y alarma, plantilla coherente")


# FS12 · Documento de diseño: Markdown y biblioteca estándar. Nada aquí usa red ni servicios.
FS12_DIR = Path("docs") / "diseno"
FS12_RETO = FS12_DIR / "reto.md"
FS12_EXAMPLES = ("plantilla.md", "caso-criba.md", "caso-rag.md")
FS12_SECTIONS = (
    "Requisitos",
    "Supuestos",
    "Números",
    "Presupuesto por petición",
    "Arquitectura pieza por pieza",
    "Plan de falla",
    "Compensaciones",
    "Métricas",
    "Defensa en cinco minutos",
    "Preguntas abiertas",
)
FS12_REQUIREMENTS = ("Funcionales", "No funcionales", "Restricciones")
FS12_HEADERS = {
    "Números": ("concepto", "valor", "unidad", "procedencia"),
    "Presupuesto por petición": ("paso", "latencia", "costo", "procedencia"),
    "Plan de falla": ("falla", "señal", "respuesta", "qué ve el usuario"),
}
# Páginas de precios de la tabla 2 del ledger del curso, consultadas el 2026-12-16.
FS12_LEDGER_PRICE_URLS = (
    "https://platform.claude.com/docs/en/about-claude/pricing",
    "https://platform.claude.com/docs/en/models/overview",
    "https://platform.openai.com/pricing/",
)
FS12_COMMENT = re.compile(r"<!--.*?-->", re.S)
FS12_SEPARATOR = re.compile(r"\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?")
FS12_URL = re.compile(r"https://[^\s|)>\]]+")
FS12_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
FS12_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
FS12_SPACE = r"[ \t ]*"
FS12_MONEY = re.compile(rf"US\${FS12_SPACE}({FS12_NUMBER})")
FS12_LATENCY = re.compile(rf"(?<![\w.,/$-])(?:{FS12_NUMBER}){FS12_SPACE}(?:ms|s|min)(?!\w)")
FS12_DASHES = frozenset({"—", "–", "-"})
# Unidades que convierten un número del texto en una cantidad que debe estar en ## Números.
FS12_UNITS = (
    "ms", "s", "min", "h", "días", "día", "tokens", "token", "tókenes", "tóken", "%",
    "GB", "MB", "KB", "vCPU", "CV/día", "CV/s", "CV", "/s", "/min", "/día", "/mes", "/h",
    "RPM", "TPM", "MTok", "millones", "empresas", "consultas", "peticiones", "llamadas",
    "borradores", "extracciones", "pasajes", "candidatos", "reclutadores", "trabajadores",
)
FS12_QUANTITY = re.compile(
    rf"US\${FS12_SPACE}(?P<money>{FS12_NUMBER})"
    rf"|(?<![\w.,/$-])(?P<number>{FS12_NUMBER}){FS12_SPACE}"
    rf"(?P<unit>{'|'.join(map(re.escape, sorted(FS12_UNITS, key=len, reverse=True)))})(?!\w)"
)
FS12_MODEL_FAILURE = re.compile(
    r"modelo|proveedor|429|demasiadas peticiones|límite de tasa|respuesta inválida", re.I
)
FS12_TRADEOFF = re.compile(r"ganamos:\s*(?P<win>.*?)\s*pagamos:\s*(?P<pay>.*)", re.I | re.S)


def _fs12_plain(cell: str) -> str:
    """Texto sin Markdown decorativo y con los espacios colapsados."""
    return " ".join(re.sub(r"[*_`]", "", cell).split())


def fs12_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """Títulos `## ` en orden y el cuerpo de cada uno, sin comentarios HTML."""
    headings: list[str] = []
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in FS12_COMMENT.sub("", text).splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
            headings.append(title)
            current = sections.setdefault(title, [])
        elif line.startswith("# "):
            current = None
        elif current is not None:
            current.append(line)
    return headings, sections


def _fs12_subsections(lines: list[str]) -> dict[str, list[str]]:
    subsections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in lines:
        if line.startswith("### "):
            current = subsections.setdefault(line[4:].strip(), [])
        elif current is not None:
            current.append(line)
    return subsections


def _fs12_content(lines: list[str]) -> list[str]:
    """Líneas con contenido: sin títulos, separadores ni encabezados de tabla."""
    stripped = [line.strip() for line in lines]
    content = []
    for index, line in enumerate(stripped):
        following = stripped[index + 1] if index + 1 < len(stripped) else ""
        if line.startswith("#") or FS12_SEPARATOR.fullmatch(line):
            continue
        if line.startswith("|") and FS12_SEPARATOR.fullmatch(following):
            continue
        if re.sub(r"[\s|*_`>#+-]", "", line):
            content.append(line)
    return content


def _fs12_cells(row: str) -> list[str]:
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def fs12_table(lines: list[str]) -> tuple[tuple[str, ...], list[list[str]]] | None:
    """Primera tabla de la sección: encabezado normalizado y filas con contenido."""
    rows: list[str] = []
    for line in lines:
        if line.strip().startswith("|"):
            rows.append(line.strip())
        elif rows:
            break
    if len(rows) < 2 or not FS12_SEPARATOR.fullmatch(rows[1]):
        return None
    header = tuple(_fs12_plain(cell).lower() for cell in _fs12_cells(rows[0]))
    data = []
    for row in rows[2:]:
        cells = _fs12_cells(row)
        if any(_fs12_plain(cell) for cell in cells):
            data.append(cells + [""] * (len(header) - len(cells)))
    return header, data


def fs12_valid_source(cell: str) -> bool:
    """Procedencia válida: `ejemplo docente`, o una URL https con fecha AAAA-MM-DD."""
    if "ejemplo docente" in _fs12_plain(cell).lower():
        return True
    if not FS12_URL.search(cell):
        return False
    for found in FS12_DATE.finditer(FS12_URL.sub(" ", cell)):
        try:
            date.fromisoformat(found.group())
        except ValueError:
            continue
        return True
    return False


def fs12_money(cell: str) -> Decimal | None:
    """Primer monto en US$ de una celda, sin pasar por float."""
    found = FS12_MONEY.search(cell)
    return Decimal(found.group(1).replace(",", "")) if found else None


def _fs12_is_dash(cell: str) -> bool:
    return _fs12_plain(cell) in FS12_DASHES


def _fs12_quote(items: list[str], limit: int = 4) -> str:
    shown = ", ".join(f"«{item}»" for item in items[:limit])
    return shown if len(items) <= limit else f"{shown} y {len(items) - limit} más"


def fs12_normalized(text: str) -> str:
    """Minúsculas, espacios colapsados y sin comentarios ni Markdown decorativo."""
    text = FS12_COMMENT.sub(" ", text).lower()
    text = re.sub(r"(?m)^\s*(?:[-+*]|\d+\.)\s+", " ", text)
    text = re.sub(r":?-{3,}:?", " ", text)
    text = re.sub(r"[#*_`>|]", " ", text)
    return " ".join(text.split())


def fs12_fingerprint(text: str) -> str:
    return hashlib.sha256(fs12_normalized(text).encode("utf-8")).hexdigest()


def _fs12_key(raw: str, money: bool) -> tuple[str, str]:
    """Clave comparable de una cifra: 2,000 y 2000 son iguales; US$2 y 2 s no."""
    return ("US$" if money else "n", str(Decimal(raw.replace(",", "")).normalize()))


def fs12_registered(rows: list[list[str]]) -> set[tuple[str, str]]:
    """Cifras registradas como valor en ## Números."""
    keys: set[tuple[str, str]] = set()
    for row in rows:
        value, unit = row[1], row[2]
        money = [found.group(1) for found in FS12_MONEY.finditer(value)]
        if money:
            keys |= {_fs12_key(raw, True) for raw in money}
        else:
            in_dollars = _fs12_plain(unit).startswith("US$")
            keys |= {_fs12_key(raw, in_dollars) for raw in re.findall(FS12_NUMBER, value)}
    return keys


def fs12_text_quantities(text: str) -> list[tuple[str, tuple[str, str]]]:
    """Cantidades con unidad fuera de ## Números, sin comentarios ni URL: (texto, clave)."""
    kept: list[str] = []
    inside = False
    for line in FS12_COMMENT.sub("", text).splitlines():
        if line.startswith(("# ", "## ")):
            inside = line.startswith("## ") and line[3:].strip() == "Números"
        if not inside:
            kept.append(line)
    body = FS12_URL.sub(" ", "\n".join(kept))
    found = []
    for match in FS12_QUANTITY.finditer(body):
        money = match.group("money")
        raw = money if money is not None else match.group("number")
        found.append((" ".join(match.group().split()), _fs12_key(raw, money is not None)))
    return found


def fs12_tradeoffs(lines: list[str]) -> list[str]:
    """Viñetas de primer nivel con Ganamos y Pagamos, ambos con contenido."""
    bullets: list[str] = []
    following = False
    for line in lines:
        if re.match(r"[-*+]\s+", line):
            bullets.append(line)
            following = True
        elif following and line[:1] in (" ", "\t") and line.strip():
            bullets[-1] += " " + line.strip()
        elif line.strip():
            following = False
    valid = []
    for bullet in bullets:
        found = FS12_TRADEOFF.search(_fs12_plain(bullet))
        if found and re.search(r"\w", found["win"]) and re.search(r"\w", found["pay"]):
            valid.append(bullet)
    return valid


def _fs12_structure(headings: list[str], sections: dict[str, list[str]]) -> str | None:
    problems = []
    missing = [title for title in FS12_SECTIONS if title not in sections]
    if missing:
        problems.append("faltan " + ", ".join(f"## {title}" for title in missing))
    present = [title for title in headings if title in FS12_SECTIONS]
    if not missing and present != list(FS12_SECTIONS):
        problems.append("cada sección va una vez y en el orden de la plantilla")
    if "Requisitos" in sections:
        subsections = _fs12_subsections(sections["Requisitos"])
        absent = [title for title in FS12_REQUIREMENTS if title not in subsections]
        if absent:
            problems.append("## Requisitos necesita " + ", ".join(f"### {title}" for title in absent))
    return "; ".join(problems) or None


def _fs12_empty(sections: dict[str, list[str]]) -> list[str]:
    empty = [f"## {title}" for title in FS12_SECTIONS if title in sections and not _fs12_content(sections[title])]
    if "Requisitos" in sections:
        subsections = _fs12_subsections(sections["Requisitos"])
        empty += [
            f"### {title}"
            for title in FS12_REQUIREMENTS
            if title in subsections and not _fs12_content(subsections[title])
        ]
    return empty


def _fs12_rows(sections: dict[str, list[str]], title: str) -> tuple[list[list[str]], str | None]:
    """Filas de la tabla de una sección, o el problema de formato."""
    table = fs12_table(sections[title])
    expected = FS12_HEADERS[title]
    if table is None or table[0][: len(expected)] != expected:
        return [], f"## {title} necesita la tabla | {' | '.join(expected)} |"
    return table[1], None


def _fs12_numbers_problem(rows: list[list[str]]) -> str | None:
    no_value, no_unit, no_source = [], [], []
    for concept, value, unit, source in (row[:4] for row in rows):
        name = _fs12_plain(concept) or "fila sin concepto"
        if not re.search(r"\d", value):
            no_value.append(name)
        if not _fs12_plain(unit) or _fs12_is_dash(unit):
            no_unit.append(name)
        if not fs12_valid_source(source):
            no_source.append(name)
    problems = []
    if no_value:
        problems.append(f"valor sin cifra en {_fs12_quote(no_value)}")
    if no_unit:
        problems.append(f"sin unidad en {_fs12_quote(no_unit)}")
    if no_source:
        problems.append(
            f"sin procedencia en {_fs12_quote(no_source)}: escribe ejemplo docente o una URL con fecha AAAA-MM-DD"
        )
    return "; ".join(problems) or None


def _fs12_budget_problem(rows: list[list[str]]) -> str | None:
    bad_latency, bad_cost, blank, no_source = [], [], [], []
    for step, latency, cost, source in (row[:4] for row in rows):
        name = _fs12_plain(step) or "fila sin paso"
        has_latency = bool(FS12_LATENCY.search(latency))
        has_cost = fs12_money(cost) is not None
        if not (has_latency or _fs12_is_dash(latency)):
            bad_latency.append(name)
        if not (has_cost or _fs12_is_dash(cost)):
            bad_cost.append(name)
        if _fs12_is_dash(latency) and _fs12_is_dash(cost):
            blank.append(name)
        if not fs12_valid_source(source):
            no_source.append(name)
    problems = []
    if bad_latency:
        problems.append(f"latencia sin ms ni s en {_fs12_quote(bad_latency)}")
    if bad_cost:
        problems.append(f"costo sin US$ en {_fs12_quote(bad_cost)}")
    if blank:
        problems.append(f"sin latencia ni costo en {_fs12_quote(blank)}")
    if no_source:
        problems.append(f"sin procedencia en {_fs12_quote(no_source)}")
    return "; ".join(problems) or None


def _fs12_total_problem(rows: list[list[str]]) -> str | None:
    last = rows[-1] if rows else None
    if last is None or _fs12_plain(last[0]).lower() != "total":
        return "la última fila de ## Presupuesto por petición se llama total"
    if not FS12_LATENCY.search(last[1]) or fs12_money(last[2]) is None:
        return "la fila total necesita latencia en ms o s y costo en US$"
    return None


def fs12_errors(text: str, examples: Mapping[str, str]) -> dict[str, str]:
    """Reglas incumplidas, una entrada por regla: {regla: mensaje}. Vacío si pasa.

    `examples` son los documentos que no se pueden copiar, por nombre. check.py pasa
    la plantilla y los dos casos; las pruebas pasan la plantilla y el otro caso.
    """
    headings, sections = fs12_sections(text)
    errors: dict[str, str] = {}
    structure = _fs12_structure(headings, sections)
    if structure:
        errors["estructura"] = structure
    empty = _fs12_empty(sections)
    if empty:
        errors["vacías"] = "sin contenido en " + ", ".join(empty)
    fingerprint = fs12_fingerprint(text)
    copies = [name for name, example in examples.items() if fs12_fingerprint(example) == fingerprint]
    if copies:
        errors["copia"] = f"mismo contenido normalizado que {', '.join(copies)}: escribe tu propio caso"

    # Una sección ausente o vacía ya tiene su mensaje: sus reglas no se repiten.
    usable = {title: sections[title] for title in FS12_SECTIONS if _fs12_content(sections.get(title, []))}
    if "Números" in usable:
        rows, problem = _fs12_rows(usable, "Números")
        problem = problem or _fs12_numbers_problem(rows)
        if problem:
            errors["números"] = problem
    if "Presupuesto por petición" in usable:
        rows, problem = _fs12_rows(usable, "Presupuesto por petición")
        budget = problem or _fs12_budget_problem(rows)
        if budget:
            errors["presupuesto"] = budget
        total = None if problem else _fs12_total_problem(rows)
        if total:
            errors["total"] = total
    if "Números" in usable and _fs12_rows(usable, "Números")[1] is None:
        registered = fs12_registered(_fs12_rows(usable, "Números")[0])
        loose: list[str] = []
        for shown, key in fs12_text_quantities(text):
            if key not in registered and shown not in loose:
                loose.append(shown)
        if loose:
            errors["cifras"] = (
                f"cantidades fuera de ## Números: {_fs12_quote(loose)}; regístralas con unidad y procedencia"
            )
    if "Plan de falla" in usable:
        rows, problem = _fs12_rows(usable, "Plan de falla")
        if problem is None and not any(FS12_MODEL_FAILURE.search(_fs12_plain(row[0])) for row in rows):
            problem = (
                "## Plan de falla necesita una fila del modelo o del proveedor: "
                "demasiadas peticiones, proveedor caído o respuesta inválida"
            )
        if problem:
            errors["falla del modelo"] = problem
    if "Compensaciones" in usable:
        count = len(fs12_tradeoffs(usable["Compensaciones"]))
        if count < 2:
            errors["compensaciones"] = (
                f"hay {count} {'compensación' if count == 1 else 'compensaciones'} "
                "con **Ganamos:** y **Pagamos:**; se necesitan al menos dos"
            )
    return errors


def fs12_examples(root: Path) -> tuple[dict[str, str], list[str]]:
    """Plantilla y casos resueltos: el reto no puede ser copia de ninguno."""
    examples: dict[str, str] = {}
    missing: list[str] = []
    for name in FS12_EXAMPLES:
        path = root / FS12_DIR / name
        if path.is_file():
            examples[name] = path.read_text(encoding="utf-8")
        else:
            missing.append(f"falta {(FS12_DIR / name).as_posix()}")
    return examples, missing


def _fs12_argument(argv: list[str]) -> str | None:
    """Ruta opcional después de --solo-reto."""
    following = argv[argv.index("--solo-reto") + 1 :][:1]
    return following[0] if following and not following[0].startswith("--") else None


def _fs12_report(text: str, examples: Mapping[str, str]) -> list[str]:
    _, sections = fs12_sections(text)
    numbers = fs12_table(sections["Números"])[1]
    docente = sum(1 for row in numbers if "ejemplo docente" in _fs12_plain(row[3]).lower())
    budget = fs12_table(sections["Presupuesto por petición"])[1]
    total = budget[-1]
    failures = fs12_table(sections["Plan de falla"])[1]
    model = sum(1 for row in failures if FS12_MODEL_FAILURE.search(_fs12_plain(row[0])))
    tradeoffs = len(fs12_tradeoffs(sections["Compensaciones"]))
    return [
        f"[ok] estructura: {len(FS12_SECTIONS)} secciones en orden, ninguna vacía",
        f"[ok] números: {len(numbers)} filas con unidad "
        f"({len(numbers) - docente} con URL y fecha, {docente} ejemplo docente)",
        f"[ok] presupuesto: {len(budget) - 1} pasos y total "
        f"{_fs12_plain(total[1])} · {_fs12_plain(total[2])}",
        f"[ok] cifras del texto: {len(fs12_text_quantities(text))} con unidad, todas en ## Números",
        f"[ok] plan de falla: {len(failures)} filas, {model} del modelo o del proveedor",
        f"[ok] compensaciones: {tradeoffs} con Ganamos y Pagamos",
        f"[ok] distinto de {', '.join(examples)}",
    ]


FS12_MUTATIONS = (
    "seccion-faltante",
    "fila-sin-procedencia",
    "cifra-sin-registro",
    "sin-falla-del-modelo",
    "documento-vacio",
    "copia-de-ejemplo",
    "cambio-vacio",
    "assert-true",
)


def _fs12_span(lines: list[str], title: str) -> tuple[int, int]:
    for start, line in enumerate(lines):
        if line.startswith("## ") and line[3:].strip() == title:
            end = next(
                (index for index in range(start + 1, len(lines)) if lines[index].startswith(("# ", "## "))),
                len(lines),
            )
            return start, end
    raise AssertionError(f"Mutante FS12 no aplicable: falta ## {title}")


def _fs12_data_rows(lines: list[str], title: str) -> list[int]:
    """Índices de las filas de datos de la primera tabla de una sección."""
    start, end = _fs12_span(lines, title)
    block: list[int] = []
    for index in range(start + 1, end):
        if lines[index].strip().startswith("|"):
            block.append(index)
        elif block:
            break
    if len(block) < 3:
        raise AssertionError(f"Mutante FS12 no aplicable: ## {title} sin filas")
    return block[2:]


def _fs12_cosmetic(text: str) -> str:
    """El mismo contenido con otro formato: espacios dobles, cursivas y espacios al final."""
    changed = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            changed.append(line)
        elif line[:1] in (" ", "\t", "|", "-", ">") or line[:1].isdigit():
            changed.append(line.replace(" ", "  ") + "  ")
        else:
            changed.append(f"_{line.strip()}_  ")
    return "\n".join(changed) + "\n"


def fs12_mutate(text: str, mutation: str, examples: Mapping[str, str]) -> str:
    """Mutante de un documento válido: check.py lo aplica al reto; las pruebas, a un caso."""
    lines = text.splitlines()
    if mutation == "seccion-faltante":
        start, end = _fs12_span(lines, "Métricas")
        del lines[start:end]
    elif mutation == "fila-sin-procedencia":
        first = _fs12_data_rows(lines, "Números")[0]
        cells = (_fs12_cells(lines[first]) + [""] * 4)[:4]
        lines[first] = "| " + " | ".join(cells[:3]) + " |  |"
    elif mutation == "cifra-sin-registro":
        _, sections = fs12_sections(text)
        table = fs12_table(sections.get("Números", []))
        registered = fs12_registered(table[1]) if table else set()
        value = 987
        while _fs12_key(str(value), False) in registered:
            value += 1
        end = _fs12_span(lines, "Supuestos")[1]
        lines[end:end] = [f"- Cada pico extra suma {value} ms.", ""]
    elif mutation == "sin-falla-del-modelo":
        rows = _fs12_data_rows(lines, "Plan de falla")
        model = [
            index for index in rows if FS12_MODEL_FAILURE.search(_fs12_plain(_fs12_cells(lines[index])[0]))
        ]
        if not model:
            raise AssertionError("Mutante FS12 no aplicable: no hay falla del modelo")
        for index in reversed(model):
            del lines[index]
    elif mutation == "documento-vacio":
        lines = [line for line in lines if line.startswith("#")]
    elif mutation in {"copia-de-ejemplo", "cambio-vacio"}:
        cases = sorted(name for name in examples if name != "plantilla.md")
        if not cases:
            raise AssertionError("Mutante FS12 no aplicable: no hay casos de ejemplo")
        if mutation == "copia-de-ejemplo":
            return examples[cases[0]]
        return _fs12_cosmetic(examples[cases[-1]])
    else:
        raise AssertionError(f"Mutante FS12 desconocido: {mutation}")
    return "\n".join(lines) + "\n"


def fs12_challenge_is_substantive(source: str) -> bool:
    """La prueba del reto pasa el documento por el verificador y revisa sus conceptos."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    assertions = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
    trivial = any(
        isinstance(assertion.test, ast.Constant)
        or (isinstance(assertion.test, ast.Name) and assertion.test.id in {"True", "False", "None"})
        for assertion in assertions
    )
    required = (
        "reto.md",
        "fs12_errors",
        "fs12_examples",
        "streaming",
        "tiempo al primer token",
        "límite de tasa",
        "Plan de falla",
    )
    forbidden = ("pytest.skip", "pytest.xfail", "pytest.mark.skip")
    return (
        len(assertions) >= 8
        and not trivial
        and all(item in source for item in required)
        and not any(item in source for item in forbidden)
    )


def _run_fs12_challenge(cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    python_paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        python_paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(python_paths)
    return subprocess.run(
        [
            PYTHON,
            "-m",
            "pytest",
            "tests/challenge/test_fs12_challenge.py",
            "-q",
            "--tb=line",
            "--color=no",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            "--noconftest",
        ],
        cwd=cwd,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def check_fs12_challenge(argument: str | None = None) -> None:
    default = (ROOT / FS12_RETO).resolve()
    path = default if argument is None else Path(argument)
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    shown = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name

    examples, missing = fs12_examples(ROOT)
    if not path.is_file():
        missing.append(f"falta {shown}")
    if missing:
        for problem in missing:
            print(f"[rojo] {problem}")
        print(f"[reto FS12] rojo: {missing[-1]}")
        raise SystemExit(1)

    text = path.read_text(encoding="utf-8")
    errors = fs12_errors(text, examples)
    if errors:
        for rule, message in errors.items():
            print(f"[rojo] {rule}: {message}")
        count = "1 regla incumplida" if len(errors) == 1 else f"{len(errors)} reglas incumplidas"
        print(f"[reto FS12] rojo: {count} en {shown}: {', '.join(errors)}")
        raise SystemExit(1)
    for line in _fs12_report(text, examples):
        print(line)
    if path != default:
        print("[aviso] ruta propia: sólo el verificador; pruebas y mutantes usan docs/diseno/reto.md")
        print("[reto FS12] verde")
        return

    challenge = Path("tests") / "challenge" / "test_fs12_challenge.py"
    if not (ROOT / challenge).is_file() or not fs12_challenge_is_substantive(
        (ROOT / challenge).read_text(encoding="utf-8")
    ):
        print("[reto FS12] rojo: la prueba del reto debe pasar el documento por el verificador")
        raise SystemExit(1)
    correct = _run_fs12_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS12] rojo: las pruebas del reto siguen en rojo")
        raise SystemExit(correct.returncode)
    print("[ok] pruebas del reto FS12 en verde")

    for mutation in FS12_MUTATIONS:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs12-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            if mutation == "assert-true":
                (copy_root / challenge).write_text("def test_vacio():\n    assert True\n", encoding="utf-8")
                substantive = fs12_challenge_is_substantive((copy_root / challenge).read_text(encoding="utf-8"))
                caught = [] if substantive else ["prueba trivial"]
                by_tests = not substantive
            else:
                mutated = fs12_mutate(text, mutation, examples)
                (copy_root / FS12_RETO).write_text(mutated, encoding="utf-8")
                caught = list(fs12_errors(mutated, examples))
                by_tests = _run_fs12_challenge(copy_root).returncode != 0
        if not (caught and by_tests):
            print(
                f"[reto FS12] rojo: el mutante {mutation} sobrevive "
                f"(verificador={bool(caught)}, pruebas={by_tests})"
            )
            raise SystemExit(1)
        print(f"[ok] mutante muerto: {mutation} · {', '.join(caught)}")
    print("[reto FS12] verde")


def check_fs6_challenge() -> None:
    challenge = ROOT / "tests" / "challenge" / "fs6_reto.py"
    source = challenge.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assertions = [node for node in ast.walk(tree) if isinstance(node, ast.Assert)]
    string_literals = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    required_literals = (
        "compose.yaml",
        "frontend",
        "Dockerfile",
        "healthcheck",
        "depends_on",
        "ports",
        "memory",
        "standalone",
    )
    trivial = any(
        isinstance(assertion.test, ast.Constant)
        or (
            isinstance(assertion.test, ast.Name)
            and assertion.test.id in {"True", "False", "None"}
        )
        for assertion in assertions
    )
    literals_present = all(
        any(required in literal for literal in string_literals)
        for required in required_literals
    )
    forbidden_calls = ("pytest.skip", "pytest.fail")
    if (
        len(assertions) < 10
        or trivial
        or not literals_present
        or any(item in source for item in forbidden_calls)
    ):
        print("[reto FS6] rojo: verifica construcción, salud, dependencia, puerto, límite y standalone")
        raise SystemExit(1)

    correct = _run_fs6_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS6] rojo: el frontend del perfil reto todavía no cumple el contrato")
        raise SystemExit(correct.returncode)

    mutations = (
        "servicio-ausente",
        "construccion-falsa",
        "sin-salud",
        "sin-dependencia",
        "sin-puerto",
        "sin-limite",
    )
    for mutation in mutations:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs6-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs6_mutation(copy_root, mutation)
            mutated = _run_fs6_challenge(copy_root)
        if mutated.returncode == 0:
            raise AssertionError(f"El reto FS6 no detectó el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS6: frontend construible, sano, dependiente y acotado")


def check_fs4_challenge() -> None:
    markers = ("<<<<<<<", "=======", ">>>>>>>")
    tracked = (ROOT / "src" / "criba_intake" / "review_checks.py").read_text(encoding="utf-8")
    if any(marker in tracked for marker in markers):
        print("[reto FS4] rojo: resuelve todos los marcadores del conflicto")
        raise SystemExit(1)

    correct = _run_fs4_challenge(ROOT)
    if correct.returncode:
        print(correct.stdout.rstrip())
        print("[reto FS4] rojo: conserva ambos lados y completa la descripción del PR")
        raise SystemExit(correct.returncode)

    mutations = ("sin-aislamiento", "sin-secretos", "descripcion-vacia")
    for mutation in mutations:
        with tempfile.TemporaryDirectory(prefix=f"criba-fs4-{mutation}-") as temporary:
            copy_root = Path(temporary) / "ai-engineer-full-stack"
            _copy_for_mutation(copy_root)
            _apply_fs4_mutation(copy_root, mutation)
            mutated = _run_fs4_challenge(copy_root)
        if mutated.returncode == 0:
            raise AssertionError(f"El reto FS4 no detectó el mutante: {mutation}")
        print(f"[ok] mutante muerto: {mutation} · SIMULACIÓN")
    print("[ok] FS4: ambos lados, descripción y checklist verificados")


def _npm(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["npm.cmd", "--prefix", "frontend", *arguments],
        cwd=ROOT,
        check=check,
        text=True,
    )


def _wait_for(url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status < 500:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Servidor no disponible: {url}")


def _stop_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        pass
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            check=False,
            capture_output=True,
        )
    else:
        process.kill()
        process.wait(timeout=10)


def check_frontend() -> None:
    _npm("run", "typecheck")
    _npm("run", "build")
    print("[ok] TypeScript y next build")
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    environment = dict(os.environ)
    environment.update(
        {
            "CRIBA_MODEL_MODE": "fake",
            "NEXT_PUBLIC_CRIBA_API_URL": "http://127.0.0.1:8000",
        }
    )
    frontend_port = os.environ.get("CRIBA_CHECK_FRONTEND_PORT", "3000")
    frontend_url = f"http://127.0.0.1:{frontend_port}"
    os.environ["CRIBA_FRONTEND_URL"] = frontend_url
    os.environ["CRIBA_TEST_SOFIA_PASSWORD"] = "sofia1234"
    os.environ["CRIBA_TEST_MARCUS_PASSWORD"] = "marcus1234"
    api = subprocess.Popen(
        [PYTHON, "-m", "criba_intake.server"],
        cwd=ROOT,
        env=environment,
        creationflags=creationflags,
    )
    frontend = subprocess.Popen(
        [
            "node",
            str(ROOT / "frontend" / "node_modules" / "next" / "dist" / "bin" / "next"),
            "start",
            "--hostname",
            "127.0.0.1",
            "-p",
            frontend_port,
        ],
        cwd=ROOT / "frontend",
        env=environment,
        creationflags=creationflags,
    )
    try:
        _wait_for("http://127.0.0.1:8000/health")
        _wait_for(f"{frontend_url}/postulaciones")
        completed = _npm("run", "test:e2e", check=False)
        if completed.returncode:
            raise SystemExit(completed.returncode)
    finally:
        _stop_tree(frontend)
        _stop_tree(api)
    print("[ok] Playwright: panel, estados, aislamiento y reto")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if "--solo-reto" in sys.argv[1:]:
        # Sólo FS12: Markdown y biblioteca estándar; sin red, Docker, DuckDB ni servicios.
        check_fs12_challenge(_fs12_argument(sys.argv[1:]))
        return
    check_pins()
    check_frontend_pins()
    check_openapi()
    check_synthetic_data()
    check_no_tracked_secrets()
    check_migration_chain()
    check_postgres_and_seed()
    check_api_isolation()
    run_tests()
    check_frontend()
    check_fs7_challenge()
    check_fs8_challenge()
    check_fs9_challenge()
    check_fs6_challenge()
    check_fs10_challenge()
    check_fs4_challenge()
    check_fs5_challenge()
    check_fs11_challenge()
    print("FS11 CHECK: VERDE")


if __name__ == "__main__":
    main()
