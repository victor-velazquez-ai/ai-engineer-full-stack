from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from criba_intake.core.config import REPO_ROOT
from criba_intake.demos.common import CapturePackage, command_for


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-3-3", args.capture_dir, command_for("api_3_3", args.capture_dir))
    suite = _run("-m", "pytest", "-m", "not live and not challenge", "-q")
    prepared = _run("-m", "pytest", "tests/demos/prepared_failure.py", "-q")
    check = _run("scripts/check.py")
    package.text("suite-green.txt", suite.stdout + suite.stderr)
    package.text("prepared-failure.txt", prepared.stdout + prepared.stderr)
    package.text("check.txt", check.stdout + check.stderr)
    results = {
        "suite_exit_code": suite.returncode,
        "prepared_failure_exit_code": prepared.returncode,
        "check_exit_code": check.returncode,
        "prepared_failure_expected_nonzero": True,
    }
    package.json("test-results.json", results)
    stdout = "\n".join(
        [
            "PYTEST + MODELO FALSO",
            f"Suite offline sin reto -> exit {suite.returncode}",
            f"Fallo preparado -> exit {prepared.returncode} (esperado no cero)",
            f"Verificación completa del reto -> exit {check.returncode}",
            "Costo: US$0 · sin red · determinista",
        ]
    )
    package.finish(stdout)
    if suite.returncode != 0 or prepared.returncode == 0 or check.returncode != 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
