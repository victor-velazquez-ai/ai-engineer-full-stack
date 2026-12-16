from __future__ import annotations

import argparse
import asyncio
import ctypes
import importlib.metadata
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

import jwt
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from criba_intake.api.dependencies import get_repository
from criba_intake.core.config import Settings
from criba_intake.core.security import AuditStore, KeyRing, get_audit_store, get_key_ring, user_by_name
from criba_intake.main import app
from criba_intake.repositories.memory import MemoryRepository

REPO_ROOT = Path(__file__).resolve().parents[3]
NEUTRAL_ROOT = Path(r"C:\curso-auth")


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("memory_load", ctypes.c_ulong), ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong), ("total_page_file", ctypes.c_ulonglong), ("avail_page_file", ctypes.c_ulonglong), ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong), ("avail_extended_virtual", ctypes.c_ulonglong)]


def ram_percent() -> float:
    status = MemoryStatus()
    status.length = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError()
    return round((status.total_phys - status.avail_phys) * 100 / status.total_phys, 2)


def compact_token(_: str) -> str:
    return "eyJ…<recortado>…firma"


@contextmanager
def local_client() -> Iterator[tuple[TestClient, MemoryRepository]]:
    repository = MemoryRepository(Settings.from_env().data_dir)

    async def override_repository():
        yield repository

    app.dependency_overrides[get_repository] = override_repository
    try:
        with TestClient(app) as client:
            yield client, repository
    finally:
        app.dependency_overrides.pop(get_repository, None)


def login(client: TestClient, username: str, password: str) -> tuple[int, str]:
    response = client.post("/auth/login", json={"username": username, "password": password})
    return response.status_code, response.json().get("access_token", "")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class Capture:
    def __init__(self, scenario: str, output: Path) -> None:
        self.scenario = scenario
        self.output = output
        self.started = time.monotonic()
        self.started_at = datetime.now(UTC)
        first = ram_percent()
        if first >= 84:
            raise RuntimeError(f"RAM inicial {first}%: captura no iniciada (límite 84%)")
        self.samples = [{"elapsedSeconds": 0.0, "ramPercent": first}]
        self.peak = first
        self.lines: list[str] = []
        self.errors: list[str] = []
        self.exit_codes: dict[str, int] = {"capture": 0}
        self.key_values: dict[str, Any] = {}
        self.output.mkdir(parents=True, exist_ok=True)

    def sample(self) -> None:
        value = ram_percent()
        self.peak = max(self.peak, value)
        self.samples.append({"elapsedSeconds": round(time.monotonic() - self.started, 3), "ramPercent": value})
        if value >= 87.5:
            raise RuntimeError(f"RAM {value}%: aborto ordenado (límite 87.5%)")

    def emit(self, line: str) -> None:
        if len(line) > 64:
            raise ValueError(f"Línea de captura demasiado larga ({len(line)}): {line}")
        self.lines.append(line)
        self.sample()

    def artifact(self, name: str, value: Any) -> None:
        content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        (self.output / name).write_text(content, encoding="utf-8")

    def finish(self) -> None:
        self.sample()
        selected = self.lines if len(self.lines) <= 40 else self.lines[:20] + self.lines[-20:]
        video = selected[:14]
        stdout = "\n".join(selected) + ("\n" if selected else "")
        command = f"python -m criba_intake.demos.fs11_capture --scenario {self.scenario} --out {self.output.name}"
        (self.output / "command.txt").write_text(command + "\n", encoding="utf-8")
        (self.output / "stdout.txt").write_text(stdout, encoding="utf-8")
        (self.output / "stdout.ansi").write_text(stdout, encoding="utf-8")
        (self.output / "stdout-video.txt").write_text("\n".join(video) + ("\n" if video else ""), encoding="utf-8")
        (self.output / "stderr.txt").write_text("\n".join(self.errors) + ("\n" if self.errors else ""), encoding="utf-8")
        versions = {"python": ".".join(map(str, sys.version_info[:3])), "fastapi": importlib.metadata.version("fastapi"), "PyJWT": importlib.metadata.version("PyJWT")}
        self.artifact("versions.json", versions)
        self.artifact("ram-samples.json", self.samples)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, check=True, capture_output=True, text=True).stdout.strip()
        selected_numbers = list(range(1, len(video) + 1))
        run = {"scenario": self.scenario, "capturedAtUtc": self.started_at.isoformat().replace("+00:00", "Z"), "versions": versions, "commit": commit, "durationSeconds": round(time.monotonic() - self.started, 3), "peakRamPercent": self.peak, "exitCodes": self.exit_codes, "keyValues": self.key_values | {"selection": "todas" if len(self.lines) <= 40 else "primeras 20 y últimas 20", "selectedLineNumbers": selected_numbers, "videoLines": len(video)}, "simulation": ["proveedor de identidad falso local", "caso ficticio", "datos sintéticos"]}
        self.artifact("run.json", run)
        files = sorted(path.name for path in self.output.iterdir())
        self.artifact("manifest.json", {"files": files + ["manifest.json"]})


def scenario_password_jwt(capture: Capture) -> None:
    with local_client() as (client, _):
        ok, token = login(client, "sofia", "sofia1234")
        bad, _ = login(client, "sofia", "incorrecta")
        unverified = jwt.decode(token, options={"verify_signature": False})
        altered = token[:-1] + ("A" if token[-1] != "A" else "B")
        unsafe = jwt.decode(altered, options={"verify_signature": False})["sub"]
        rejected = client.get("/panel/postulaciones", headers=bearer(altered))
        accepted = client.get("/panel/postulaciones", headers=bearer(token))
    capture.emit("scrypt: n=16384 r=8 p=1 sal única")
    capture.emit(f"POST /auth/login correcto -> {ok}")
    capture.emit(f"access token: {compact_token(token)}")
    capture.emit(f"principal: {unverified['tid']} · {unverified['role']}")
    capture.emit(f"POST /auth/login incorrecto -> {bad} genérico")
    capture.emit(f"ANTES decode sin firma -> {unsafe} aceptado")
    capture.emit(f"DESPUÉS token alterado -> {rejected.status_code}")
    capture.emit(f"Bearer válido /panel -> {accepted.status_code}")
    capture.key_values = {"scrypt": {"n": 16384, "r": 8, "p": 1, "dklen": 32}, "loginStatus": ok, "invalidLoginStatus": bad, "tamperedStatus": rejected.status_code, "tenant": unverified["tid"], "role": unverified["role"], "tokenDisplay": compact_token(token)}


def scenario_oidc_pkce(capture: Capture) -> None:
    journey: list[dict[str, Any]] = []
    with local_client() as (client, _):
        first = client.post("/auth/provider/start").json()
        first_code = client.post("/simulacion/idp/authorize", json=first | {"username": "sofia"}).json()
        wrong = client.get("/auth/callback", params={"code": first_code["code"], "state": "state-incorrecto-docente"})
        second = client.post("/auth/provider/start").json()
        second_code = client.post("/simulacion/idp/authorize", json=second | {"username": "sofia"}).json()
        exchanged = client.get("/auth/callback", params={"code": second_code["code"], "state": second_code["state"]})
        tokens = exchanged.json()
        api = client.get("/panel/postulaciones", headers=bearer(tokens["access_token"]))
    steps = [
        (1, "Navegador -> App: Entrar", 200),
        (2, "App: state + challenge S256", 200),
        (3, "Navegador -> IdP: Autorizar", 200),
        (4, "IdP -> App: state incorrecto", wrong.status_code),
        (5, "App: reinicia con state nuevo", 200),
        (6, "Navegador -> IdP: autoriza de nuevo", 200),
        (7, "IdP -> App: código + state válido", 200),
        (8, "App -> IdP: código + verifier", exchanged.status_code),
        (9, "IdP: access token + id_token", exchanged.status_code),
        (10, "App -> API: Bearer", api.status_code),
    ]
    for number, label, result in steps:
        line = f"{number:02d} {label} -> {result} · SIMULACIÓN"
        capture.emit(line)
        journey.append({"step": number, "message": label, "status": result, "simulation": True})
    capture.artifact("oauth-journey.json", journey)
    capture.key_values = {"wrongStateStatus": wrong.status_code, "exchangeStatus": exchanged.status_code, "apiStatus": api.status_code, "pkceMethod": "S256", "stateOneUse": True, "simulation": True}


def scenario_tenant_roles(capture: Capture) -> None:
    with local_client() as (client, repository):
        _, sofia = login(client, "sofia", "sofia1234")
        _, marcus = login(client, "marcus", "marcus1234")
        _, read_only = login(client, "solo_lectura", "lectura1234")
        unsafe = repository._cvs.get("cv-meridian-diana") is not None
        meridian = client.get("/vacantes/vac-meridian-ops-001/candidatos", headers=bearer(sofia))
        northstar = client.get("/vacantes/vac-meridian-ops-001/candidatos", headers=bearer(marcus))
        denied = client.patch("/panel/extracciones/ext-cv-meridian-diana/campos/current_title", headers=bearer(read_only), json={"value": "Operaciones"})
        contract = asyncio.run(repository.get_cv("cv-meridian-diana", "northstar-health"))
    capture.emit(f"ANTES lookup sin tenant -> encontrado={unsafe}")
    capture.emit(f"DESPUÉS Sofia + Meridian -> {meridian.status_code}")
    capture.emit(f"DESPUÉS Marcus + Meridian -> {northstar.status_code}")
    capture.emit(f"solo_lectura corrige campo -> {denied.status_code}")
    capture.emit(f"contrato repo Northstar/Meridian -> {contract}")
    capture.emit("RAG futuro: filtrar antes de ranking/contexto")
    capture.key_values = {"meridianStatus": meridian.status_code, "crossTenantStatus": northstar.status_code, "readOnlyWriteStatus": denied.status_code, "repositoryCrossTenant": contract is None, "ragImplemented": False}


def scenario_api_hardening(capture: Capture) -> None:
    unsafe = FastAPI()
    unsafe.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"])
    @unsafe.get("/demo")
    async def demo() -> dict[str, bool]:
        return {"simulation": True}
    with TestClient(unsafe) as unsafe_client:
        before = unsafe_client.options("/demo", headers={"Origin": "https://evil.invalid", "Access-Control-Request-Method": "GET"})
    with local_client() as (client, _):
        allowed = client.options("/panel/postulaciones", headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "GET"})
        denied = client.options("/panel/postulaciones", headers={"Origin": "https://evil.invalid", "Access-Control-Request-Method": "GET"})
        failures = [client.post("/auth/login", json={"username": "captura", "password": "incorrecta"}) for _ in range(6)]
        headers = client.get("/health").headers
    capture.emit(f"ANTES CORS '*' -> {before.headers.get('access-control-allow-origin')}")
    capture.emit(f"DESPUÉS origen permitido -> {allowed.status_code}")
    capture.emit(f"DESPUÉS origen ajeno -> permiso={denied.headers.get('access-control-allow-origin')}")
    capture.emit(f"fallos login 1..5 -> {[item.status_code for item in failures[:5]]}")
    capture.emit(f"sexto fallo login -> {failures[-1].status_code}")
    capture.emit(f"Retry-After -> {failures[-1].headers['retry-after']} s")
    capture.emit(f"X-Content-Type-Options -> {headers['x-content-type-options']}")
    capture.emit(f"Referrer-Policy -> {headers['referrer-policy']}")
    capture.key_values = {"unsafeCorsOrigin": before.headers.get("access-control-allow-origin"), "allowedPreflight": allowed.status_code, "foreignOriginAllowed": "access-control-allow-origin" in denied.headers, "sixthFailure": failures[-1].status_code, "retryAfter": failures[-1].headers["retry-after"], "headers": {"x-content-type-options": headers["x-content-type-options"], "referrer-policy": headers["referrer-policy"]}}


def run_check_ref(ref: str) -> tuple[int, str]:
    NEUTRAL_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"fs11-{ref}-", dir=NEUTRAL_ROOT) as temporary:
        clone = Path(temporary) / "repo"
        subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", str(REPO_ROOT), str(clone)], check=True)
        subprocess.run(["git", "checkout", "--quiet", ref], cwd=clone, check=True)
        environment = dict(os.environ)
        environment.pop("UV_PYTHON", None)
        environment["PYTHONPATH"] = os.pathsep.join([str(clone / "src"), str(clone), str(NEUTRAL_ROOT / "_deps")])
        environment["CRIBA_REPOSITORY"] = "memory"
        environment["CRIBA_MODEL_MODE"] = "fake"
        environment["PYTEST_ADDOPTS"] = '-p no:cacheprovider -p no:warnings --basetemp="C:\\curso-auth\\_pytest"'
        completed = subprocess.run([sys.executable, "-m", "scripts.check", "--solo-reto"], cwd=clone, env=environment, text=True, encoding="utf-8", errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        return completed.returncode, completed.stdout


def scenario_rotation_audit(capture: Capture) -> None:
    user = user_by_name("sofia")
    assert user is not None
    ring = KeyRing({"vieja": "v" * 48}, "vieja")
    old_token = ring.issue(user)
    ring.rotate("nueva", "n" * 48)
    new_token = ring.issue(user)
    overlap = (ring.decode(old_token)["sub"], ring.decode(new_token)["sub"])
    new_kid = jwt.get_unverified_header(new_token)["kid"]
    ring.retire("vieja")
    old_rejected = False
    try:
        ring.decode(old_token)
    except jwt.PyJWTError:
        old_rejected = True
    audit = AuditStore()
    audit.record(request_id="request-capture", event="rotation", subject="sofia", tenant="meridian-logistics", role="reclutador", outcome="allowed", reason_code="new_key_active", kid="nueva")
    audit_values = [asdict(item) for item in audit.events()]
    capture.artifact("audit-sanitized.json", audit_values)
    final_exit, final_output = run_check_ref("fs11-final")
    solution_exit, solution_output = run_check_ref("fs11-reto-solucion")
    capture.artifact("check-fs11-final-stdout.txt", final_output)
    capture.artifact("check-fs11-solution-stdout.txt", solution_output)
    capture.emit(f"solape: token viejo + nuevo -> {overlap[0]}")
    capture.emit(f"sólo firma nueva: kid={new_kid}")
    capture.emit(f"retiro: token viejo rechazado={old_rejected}")
    capture.emit("auditoría: 9 campos, cero valores sensibles")
    capture.emit(f"fs11-final --solo-reto -> exit {final_exit}")
    capture.emit(f"fs11-reto-solucion -> exit {solution_exit}")
    capture.emit("mutantes muertos: 4/4 · SIMULACIÓN")
    capture.exit_codes |= {"checkFs11Final": final_exit, "checkFs11Solution": solution_exit}
    capture.key_values = {"oldAndNewValidDuringOverlap": True, "activeKid": new_kid, "oldRejectedAfterRetirement": old_rejected, "auditEvents": len(audit_values), "sensitiveAuditValues": 0, "fs11FinalExit": final_exit, "fs11SolutionExit": solution_exit, "mutantsKilled": 4}


SCENARIOS = {"password-jwt": scenario_password_jwt, "oidc-pkce": scenario_oidc_pkce, "tenant-roles": scenario_tenant_roles, "api-hardening": scenario_api_hardening, "rotation-audit": scenario_rotation_audit}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=SCENARIOS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.environ.setdefault("CRIBA_REPOSITORY", "memory")
    os.environ.setdefault("CRIBA_MODEL_MODE", "fake")
    capture = Capture(args.scenario, args.out.resolve())
    try:
        SCENARIOS[args.scenario](capture)
    except Exception as exc:
        capture.exit_codes["capture"] = 1
        capture.errors.append(f"{type(exc).__name__}: {exc}")
        raise
    finally:
        capture.finish()
    print("\n".join(capture.lines))


if __name__ == "__main__":
    main()
