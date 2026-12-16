"""Un solo Postgres embebido reutilizable para las demos de FS2."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from criba_intake.core.config import REPO_ROOT


CACHE_ROOT = REPO_ROOT / ".cache"
PGDATA = CACHE_ROOT / "pgdata"
RUNTIME_DIR = CACHE_ROOT / "embedded-postgres-runtime"
START_LOCK = CACHE_ROOT / "postgres-start.lock"
DATABASE_NAME = "criba"


@contextmanager
def _byte_lock(path: Path) -> Iterator[None]:
    """Lock de un byte para serializar arranque y apagado en Windows."""
    import msvcrt

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _embedded_module() -> Any:
    import embedded_postgres
    import fasteners

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    server_class = embedded_postgres.PostgresServer
    server_class.runtime_path = RUNTIME_DIR
    server_class.lock_path = RUNTIME_DIR / ".lockfile"
    server_class._lock = fasteners.InterProcessLock(server_class.lock_path)
    return embedded_postgres


def _sqlalchemy_url(uri: str) -> str:
    return uri.replace("postgresql://", "postgresql+psycopg://", 1)


def configured_url() -> str | None:
    value = os.getenv("CRIBA_DATABASE_URL", "").strip()
    if not value:
        return None
    return _sqlalchemy_url(value)


def _ensure_database(server: Any) -> None:
    import psycopg

    with psycopg.connect(server.get_uri("postgres"), autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE_NAME,)
        ).fetchone()
        if not exists:
            connection.execute(f'CREATE DATABASE "{DATABASE_NAME}"')
    with psycopg.connect(server.get_uri(DATABASE_NAME), autocommit=True) as connection:
        connection.execute("CREATE EXTENSION IF NOT EXISTS vector")


def start_database(*, keep_running: bool = True) -> Any:
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    with _byte_lock(START_LOCK):
        server = _embedded_module().get_server(
            PGDATA, cleanup_mode=None if keep_running else "stop"
        )
        _ensure_database(server)
        return server


def stop_database() -> bool:
    if configured_url() or not (PGDATA / "postmaster.pid").exists():
        return False
    with _byte_lock(START_LOCK):
        server = _embedded_module().get_server(PGDATA, cleanup_mode="stop")
        server._cleanup()
    return True


def database_url() -> str:
    external = configured_url()
    if external:
        return external
    return _sqlalchemy_url(start_database(keep_running=True).get_uri(DATABASE_NAME))


def server_info(server: Any | None = None) -> dict[str, Any]:
    import psycopg

    external = configured_url()
    if external:
        raw_url = external.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(raw_url) as connection:
            version = connection.execute("SHOW server_version").fetchone()[0]
            extension = connection.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            ).fetchone()[0]
        return {
            "running": True,
            "server_version": version,
            "pgvector_extversion": extension,
            "lifecycle": "external",
            "database": DATABASE_NAME,
        }
    current = server or start_database(keep_running=True)
    with psycopg.connect(current.get_uri(DATABASE_NAME)) as connection:
        version = connection.execute("SHOW server_version").fetchone()[0]
        extension = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()[0]
    return {
        "running": True,
        "server_version": version,
        "pgvector_extversion": extension,
        "pid": current.get_pid(),
        "pgdata": str(PGDATA),
        "database": DATABASE_NAME,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("up", "down", "status"))
    args = parser.parse_args()
    if args.command == "down":
        print(json.dumps({"stopped": stop_database()}))
        return
    if args.command == "status" and not configured_url() and not (PGDATA / "postmaster.pid").exists():
        print(json.dumps({"running": False, "database": DATABASE_NAME}, indent=2))
        return
    server = None if configured_url() else start_database(keep_running=True)
    print(json.dumps(server_info(server), indent=2))


if __name__ == "__main__":
    main()

