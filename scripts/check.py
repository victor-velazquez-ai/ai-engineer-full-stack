"""Verificación automática de FS1; corre sin red ni clave."""

from __future__ import annotations

import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path

from criba_intake.main import app


ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "fastapi": "0.168.1",
    "pydantic": "2.14.4",
    "uvicorn": "0.57.0",
    "httpx": "0.29.0",
    "pytest": "9.2.0",
    "openai": "3.69.1",
    "python-multipart": "0.0.34",
}


def check_pins() -> None:
    actual = {name: importlib.metadata.version(name) for name in PINS}
    assert actual == PINS, f"Pins distintos: {actual}"
    print("[ok] pins instalados")


def check_openapi() -> None:
    frozen = json.loads((ROOT / "docs" / "fs1" / "contrato-openapi.json").read_text(encoding="utf-8"))
    assert app.openapi() == frozen, "OpenAPI cambió; ejecuta scripts/export_openapi.py y revisa el diff"
    required = {
        "/health",
        "/cvs",
        "/cvs/{cv_id}",
        "/cvs/{cv_id}/extracciones",
        "/cvs/{cv_id}/resumen/stream",
        "/vacantes/{vacante_id}/candidatos",
    }
    assert required == set(frozen["paths"])
    print("[ok] contrato OpenAPI congelado")


def check_synthetic_data() -> None:
    data_dir = ROOT / "data" / "fs1"
    gold = json.loads((data_dir / "gold.json").read_text(encoding="utf-8"))
    assert gold["label"].startswith("CV SINTÉTICO")
    names = {item["profile"]["full_name"] for item in gold["documents"].values()}
    assert names == {"Diana Ortiz", "Maya Chen", "Omar Haddad"}
    tenants = {item["tenant_id"] for item in gold["documents"].values()}
    assert tenants == {"meridian-logistics", "northstar-health"}
    for item in gold["documents"].values():
        profile = item["profile"]
        assert profile["email"].endswith("@example.com")
        assert "+1-202-555-01" in profile["phone"]
        pdf = (data_dir / item["filename"]).read_bytes()
        assert b"CV SINT" in pdf and b"CASO FICTICIO" in pdf
    print("[ok] fixtures ficticios y rotulados")


def check_no_tracked_secrets() -> None:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    paths = [Path(raw.decode("utf-8")) for raw in result.stdout.split(b"\0") if raw]
    forbidden_paths = [path for path in paths if path.name == ".env" or "clave" in path.name.lower() or path.parts[:1] == ("local",)]
    assert not forbidden_paths, f"Archivos sensibles versionados: {forbidden_paths}"
    for relative in paths:
        path = ROOT / relative
        if path.suffix.lower() in {".pdf", ".png", ".webm"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not any(line.startswith("OPENAI_API_KEY=") and line.split("=", 1)[1].strip() for line in text.splitlines())
    print("[ok] cero secretos versionados")


def run_tests() -> None:
    command = [sys.executable, "-m", "pytest", "-m", "not live", "-q"]
    completed = subprocess.run(command, cwd=ROOT, check=False)
    if completed.returncode:
        raise SystemExit(completed.returncode)
    print("[ok] pruebas offline y reto")


def main() -> None:
    check_pins()
    check_openapi()
    check_synthetic_data()
    check_no_tracked_secrets()
    run_tests()
    print("FS1 CHECK: VERDE")


if __name__ == "__main__":
    main()
