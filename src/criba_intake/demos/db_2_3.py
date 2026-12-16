from __future__ import annotations

import os
import subprocess
import sys
import time

from criba_intake.core.config import REPO_ROOT
from criba_intake.demos.db_common import capture_argument, write_capture


def _run(*arguments: str) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, *arguments],
        cwd=REPO_ROOT,
        check=False,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
    )
    return {
        "command": "python " + " ".join(arguments),
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    traces = [
        _run("-m", "alembic", "current"),
        _run("-m", "alembic", "downgrade", "-1"),
        _run("-m", "alembic", "upgrade", "head"),
        _run("scripts/check.py"),
    ]
    if any(trace["returncode"] != 0 for trace in traces):
        raise SystemExit("Falló un comando de la evidencia de migraciones")
    current = str(traces[0]["stdout"]).strip()
    check_lines = [line for line in str(traces[-1]["stdout"]).splitlines() if line.strip()]
    stdout = "\n".join(
        [
            "ALEMBIC · CADENA REAL Y RETO VERDE",
            f"current: {current}",
            "downgrade -1: 0 · upgrade head: 0",
            *check_lines[-9:],
        ]
    )
    write_capture(
        lesson_id="db-2-3",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={"migration-trace.json": traces},
        key_values={"current": current, "downgrade": 0, "upgrade": 0, "check": "FS2 CHECK: VERDE"},
    )


if __name__ == "__main__":
    main()

