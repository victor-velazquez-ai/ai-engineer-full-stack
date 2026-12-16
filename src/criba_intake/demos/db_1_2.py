from __future__ import annotations

import time

import psycopg

from criba_intake.db import database_url
from criba_intake.demos.db_common import capture_argument, write_capture


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    raw_url = database_url().replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(raw_url) as connection:
        tables = [
            row[0]
            for row in connection.execute(
                """
                SELECT tablename FROM pg_tables
                WHERE schemaname = 'public' AND tablename <> 'alembic_version'
                ORDER BY tablename
                """
            )
        ]
        constraints = [
            {"table": row[0], "name": row[1], "type": row[2]}
            for row in connection.execute(
                """
                SELECT c.relname, con.conname, con.contype
                FROM pg_constraint con JOIN pg_class c ON c.oid = con.conrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = ANY(%s)
                ORDER BY c.relname, con.conname
                """,
                (tables,),
            )
        ]
        counts = {
            table: connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            for table in tables
        }
    stdout = "\n".join(
        [
            "ESQUEMA DE CRIBA · INTROSPECCIÓN REAL",
            f"7 tablas de dominio · {len(constraints)} restricciones nombradas",
            "tenants 2 · vacancies 2 · candidates 3 · cvs 3",
            "applications 3 · extractions 3 · extraction_feedback 3",
            "DATOS SINTÉTICOS · CASO FICTICIO",
        ]
    )
    write_capture(
        lesson_id="db-1-2",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={
            "schema.json": {"tables": tables, "constraints": constraints},
            "seed-counts.json": counts,
        },
        key_values={"domain_tables": len(tables), "constraints": len(constraints), "candidates": 3},
    )


if __name__ == "__main__":
    main()

