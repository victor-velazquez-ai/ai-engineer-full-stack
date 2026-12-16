from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from criba_intake.core.config import REPO_ROOT
from criba_intake.db import server_info


PACKAGE_NAMES = (
    "alembic",
    "fastapi",
    "pgvector",
    "psycopg",
    "psycopg-pool",
    "pydantic",
    "sqlalchemy",
)


def capture_argument() -> Path:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", type=Path, required=True)
    return parser.parse_args().capture_dir.resolve()


def git_output(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def write_capture(
    *,
    lesson_id: str,
    capture_dir: Path,
    started_ns: int,
    stdout: str,
    artifacts: dict[str, Any],
    key_values: dict[str, Any],
) -> None:
    capture_dir.mkdir(parents=True, exist_ok=True)
    command = (
        f'uv run --frozen python -m criba_intake.demos.{lesson_id.replace("-", "_")} '
        f'--capture-dir "{capture_dir}"'
    )
    duration_ns = time.perf_counter_ns() - started_ns
    info = server_info()
    run = {
        "schema_version": 1,
        "lesson_id": lesson_id,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "command": command,
        "duration_ns": duration_ns,
        "display": {"duration_seconds": f"{duration_ns / 1_000_000_000:.3f} s"},
        "git_commit": git_output("rev-parse", "HEAD"),
        "git_dirty": bool(git_output("status", "--porcelain")),
        "git_tag": git_output("describe", "--tags", "--exact-match"),
        "python_version": "3.12.12",
        "database": {
            "postgres": info["server_version"],
            "pgvector_extension": info["pgvector_extversion"],
        },
        "package_versions": {
            name: importlib.metadata.version(name) for name in PACKAGE_NAMES
        },
        "labels": ["CASO FICTICIO", "DATOS SINTÉTICOS"],
        "network_calls": 0,
        "openai_calls": 0,
        "key_values": key_values,
    }
    text_files = {
        "command.txt": command + "\n",
        "stdout.txt": stdout.rstrip() + "\n",
        "stdout.ansi": stdout.rstrip() + "\n",
        "stderr.txt": "",
        "run.json": json.dumps(run, indent=2, ensure_ascii=False, default=str) + "\n",
    }
    for name, content in text_files.items():
        (capture_dir / name).write_text(content, encoding="utf-8")
    for name, content in artifacts.items():
        (capture_dir / name).write_text(
            json.dumps(content, indent=2, ensure_ascii=False, default=str) + "\n",
            encoding="utf-8",
        )
    manifest_entries = []
    for path in sorted(capture_dir.iterdir()):
        if not path.is_file() or path.name == "manifest.json":
            continue
        payload = path.read_bytes()
        manifest_entries.append(
            {"path": path.name, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        )
    package_hash = hashlib.sha256(
        "".join(entry["sha256"] for entry in manifest_entries).encode()
    ).hexdigest()
    manifest = {"schema_version": 1, "files": manifest_entries, "package_sha256": package_hash}
    (capture_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    sys.stdout.reconfigure(encoding="utf-8")
    print(stdout)

