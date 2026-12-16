from __future__ import annotations

import time

import psycopg

from criba_intake.db import database_url, server_info
from criba_intake.demos.db_common import capture_argument, write_capture


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    info = server_info()
    raw_url = database_url().replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(raw_url) as connection:
        database, user = connection.execute("SELECT current_database(), current_user").fetchone()
    visible = {
        "running": info["running"],
        "postgres": info["server_version"],
        "pgvector": info["pgvector_extversion"],
        "database": database,
        "role": user,
        "binding": "localhost",
        "storage": "volumen de Docker Compose",
    }
    stdout = "\n".join(
        [
            "POSTGRES LOCAL · ESTADO REAL",
            f"PostgreSQL {visible['postgres']} · pgvector {visible['pgvector']}",
            f"Base {database} · rol {user} · localhost",
            "Datos en volumen de Docker Compose · sin llamadas externas",
        ]
    )
    write_capture(
        lesson_id="db-1-1",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={"database-status.json": visible},
        key_values={"postgres": visible["postgres"], "pgvector": visible["pgvector"]},
    )


if __name__ == "__main__":
    main()

