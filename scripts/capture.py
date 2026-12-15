"""Genera en secuencia las capturas offline de las diez lecciones FS1."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


LESSONS = [
    ("api_1_1", "api-1-1", None),
    ("api_1_2", "api-1-2", None),
    ("api_1_3", "api-1-3", None),
    ("api_2_1", "api-2-1", None),
    ("api_2_2", "api-2-2", None),
    ("api_2_3", "api-2-3", "fake"),
    ("api_2_4", "api-2-4", "fake"),
    ("api_3_1", "api-3-1", None),
    ("api_3_2", "api-3-2", None),
    ("api_3_3", "api-3-3", None),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets-root", required=True, type=Path)
    args = parser.parse_args()
    for module, lesson_id, provider in LESSONS:
        command = [sys.executable, "-m", f"criba_intake.demos.{module}"]
        if provider:
            command.extend(["--provider", provider])
        command.extend(["--capture-dir", str(args.assets_root / lesson_id)])
        print(f"[capture] {lesson_id}", flush=True)
        completed = subprocess.run(command, check=False)
        if completed.returncode:
            raise SystemExit(completed.returncode)


if __name__ == "__main__":
    main()
