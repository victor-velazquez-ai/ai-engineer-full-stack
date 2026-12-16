"""Verificación acumulada FS1–FS9, FS10 y FS11."""

from __future__ import annotations

import asyncio
import ast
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
from decimal import Decimal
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
            "and not fs9_challenge",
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
        root, ("access-inventory.json", "api-policy.json", "worker-policy.json")
    )
    if errors:
        return errors
    inventory = documents["access-inventory.json"]
    errors = fs9_inventory_errors(inventory, root)
    if errors:
        return errors  # sin inventario aprobado no hay contra qué comparar
    for process in FS9_PROCESSES:
        name = f"{process}-policy.json"
        errors += fs9_policy_errors(documents[name], fs9_approved_pairs(inventory, process), name)
    return errors


def _fs9_report(root: Path) -> None:
    inventory = fs9_read_json(root / "infra" / "access-inventory.json")
    counts = ", ".join(
        f"{process} {len(inventory['processes'][process]['target'])}" for process in FS9_PROCESSES
    )
    print(f"[ok] inventario aprobado: permisos objetivo {counts}; observed sin AWS")
    for process in FS9_PROCESSES:
        print(f"[ok] {process}-policy.json: conjunto exacto acción/recurso, sin comodines")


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
    )
    forbidden = ("pytest.skip", "pytest.xfail")
    return (
        len(assertions) >= 6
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
    print("[ok] FS9: políticas exactas contra el inventario aprobado, sin comodines")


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
        # Sólo FS9: JSON y biblioteca estándar; sin AWS, red, Docker, DuckDB ni servicios.
        check_fs9_challenge()
        print("FS9 RETO: VERDE")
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
    check_fs6_challenge()
    check_fs10_challenge()
    check_fs4_challenge()
    check_fs5_challenge()
    check_fs11_challenge()
    print("FS11 CHECK: VERDE")


if __name__ == "__main__":
    main()
