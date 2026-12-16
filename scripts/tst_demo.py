"""Captura roja/verde de FS10 sin modificar el repositorio original."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _copy_repo(destination: Path) -> None:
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


def _mutate_profile_field(copy_root: Path) -> None:
    model_path = copy_root / "src" / "criba_intake" / "domain" / "models.py"
    original = model_path.read_text(encoding="utf-8")
    before = "class PanelExtraction(StrictModel):\n    id: str\n    provider: Literal[\"fake\", \"openai\"]\n    model: str\n    profile: CandidateProfile\n"
    after = before.replace("    profile: CandidateProfile\n", "    candidate_profile: CandidateProfile\n")
    if original.count(before) != 1:
        raise RuntimeError("No se encontró el campo backend esperado para la simulación")
    model_path.write_text(original.replace(before, after), encoding="utf-8")


def _run_contract(cwd: Path) -> tuple[subprocess.CompletedProcess[str], float]:
    environment = dict(os.environ)
    paths = [str(cwd / "src"), str(cwd)]
    if environment.get("PYTHONPATH"):
        paths.append(environment["PYTHONPATH"])
    environment["PYTHONPATH"] = os.pathsep.join(paths)
    environment["CRIBA_MODEL_MODE"] = "fake"
    started = time.perf_counter()
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/contracts/test_frontend_contract.py",
            "-q",
            "--tb=short",
            "--color=yes",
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
    return completed, time.perf_counter() - started


def _trim(raw: str) -> tuple[str, str]:
    lines = raw.splitlines()
    kept = lines if len(lines) <= 40 else lines[-40:]
    suffix = "todas" if len(lines) <= 40 else f"últimas 40 de {len(lines)}"
    return "\n".join(kept) + "\n", suffix


def _write_output(directory: Path, name: str, raw: str) -> str:
    trimmed, kept = _trim(raw)
    (directory / f"{name}.ansi").write_text(trimmed, encoding="utf-8")
    (directory / f"{name}.txt").write_text(ANSI.sub("", trimmed), encoding="utf-8")
    return kept


def _git_commit() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()


def _manifest(directory: Path) -> dict[str, object]:
    files = []
    for path in sorted(directory.iterdir()):
        if path.name == "manifest.json" or not path.is_file():
            continue
        payload = path.read_bytes()
        files.append(
            {"path": path.name, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        )
    return {"schema_version": 1, "files": files}


def capture(output: Path) -> int:
    output.mkdir(parents=True, exist_ok=True)
    command = f'uv run --frozen python scripts/tst_demo.py capture --mutation rename-profile --out "{output}"'
    (output / "command.txt").write_text(command + "\n", encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="criba-fs10-") as temporary:
        copy_root = Path(temporary) / "ai-engineer-full-stack"
        _copy_repo(copy_root)
        _mutate_profile_field(copy_root)
        red, red_duration = _run_contract(copy_root)
    green, green_duration = _run_contract(ROOT)

    red_lines = _write_output(output, "stdout", red.stdout)
    green_lines = _write_output(output, "green", green.stdout)
    (output / "stderr.txt").write_text("", encoding="utf-8")
    run = {
        "schema_version": 1,
        "lesson_id": "tst-2-1",
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "label": "CASO FICTICIO · SIMULACIÓN · mutante intencional",
        "repo_commit": _git_commit(),
        "python_version": ".".join(map(str, sys.version_info[:3])),
        "package_versions": {
            "pytest": importlib.metadata.version("pytest"),
            "pytest-cov": importlib.metadata.version("pytest-cov"),
        },
        "postgres": "no aplica",
        "external_calls": 0,
        "mutation": "PanelExtraction.profile → candidate_profile en copia temporal",
        "red": {
            "exit_code": red.returncode,
            "duration_seconds": round(red_duration, 3),
            "kept_lines": red_lines,
        },
        "green": {
            "exit_code": green.returncode,
            "duration_seconds": round(green_duration, 3),
            "kept_lines": green_lines,
        },
        "key_values": {"contract_tests": 1, "expected_red": True, "restored_green": True},
    }
    (output / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "manifest.json").write_text(
        json.dumps(_manifest(output), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if red.returncode == 0 or green.returncode != 0:
        print("La demostración no produjo el rojo/verde esperado.")
        return 1
    print("SIMULACIÓN: el contrato detectó profile → candidate_profile en la copia temporal.")
    print("REPO ORIGINAL: contrato verde.")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    capture_parser = subparsers.add_parser("capture")
    capture_parser.add_argument("--mutation", choices=["rename-profile"], required=True)
    capture_parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.command == "capture":
        return capture(arguments.out.resolve())
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
