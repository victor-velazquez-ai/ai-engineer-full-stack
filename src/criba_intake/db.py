"""Control de PostgreSQL con Docker Compose y conexión externa explícita."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from typing import Any

from criba_intake.core.config import REPO_ROOT


DATABASE_NAME = "criba"
COMPOSE_COMMAND = "docker compose up -d --wait"


def _sqlalchemy_url(uri: str) -> str:
    return uri.replace("postgresql://", "postgresql+psycopg://", 1)


def configured_url() -> str | None:
    value = os.getenv("CRIBA_DATABASE_URL", "").strip()
    return _sqlalchemy_url(value) if value else None


def database_url() -> str:
    value = configured_url()
    if value is None:
        raise RuntimeError(
            "Define CRIBA_DATABASE_URL antes de acceder a PostgreSQL; "
            f"para levantarlo usa `{COMPOSE_COMMAND}`."
        )
    return value


def server_info() -> dict[str, Any]:
    import psycopg

    raw_url = database_url().replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(raw_url) as connection:
        version = connection.execute("SHOW server_version").fetchone()[0]
        extension = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()[0]
        database, user = connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
    return {
        "running": True,
        "server_version": str(version).split()[0],
        "pgvector_extversion": extension,
        "lifecycle": "external",
        "database": database,
        "role": user,
    }


def _compose(*arguments: str) -> None:
    subprocess.run(["docker", "compose", *arguments], cwd=REPO_ROOT, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("up", "down", "status"))
    args = parser.parse_args()
    if args.command == "up":
        _compose("up", "-d", "--wait")
        print(json.dumps({"started": True, "lifecycle": "docker-compose"}, indent=2))
    elif args.command == "down":
        _compose("down")
        print(json.dumps({"stopped": True, "lifecycle": "docker-compose"}, indent=2))
    else:
        print(json.dumps(server_info(), indent=2))


if __name__ == "__main__":
    main()
