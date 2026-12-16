from __future__ import annotations

import time

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from criba_intake.db import database_url
from criba_intake.demos.db_common import capture_argument, write_capture
from criba_intake.persistence.models import Candidate


def _query_once(tenant_id: str) -> tuple[list[str], str, object]:
    engine = create_engine(database_url(), pool_pre_ping=True)
    emitted: list[tuple[str, object]] = []

    @event.listens_for(engine, "before_cursor_execute")
    def capture_sql(_connection, _cursor, statement, parameters, _context, _many) -> None:
        emitted.append((statement, parameters))

    with Session(engine) as session:
        names = list(
            session.scalars(
                select(Candidate.full_name)
                .where(Candidate.tenant_id == tenant_id)
                .order_by(Candidate.full_name)
            )
        )
    engine.dispose()
    statement, parameters = emitted[-1]
    return names, statement, parameters


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    before, sql, parameters = _query_once("meridian-logistics")
    after, _, _ = _query_once("meridian-logistics")
    hidden, _, _ = _query_once("northstar-health")
    stdout = "\n".join(
        [
            "SQLALCHEMY 2.1 · SQL EMITIDO REAL",
            "select(Candidate) con tenant_id enlazado",
            f"Antes de reiniciar sesión: {', '.join(before)}",
            f"Después de reiniciar sesión: {', '.join(after)}",
            f"Northstar sólo ve: {', '.join(hidden)}",
            "La persistencia sobrevivió a cerrar motor y sesión · DATOS SINTÉTICOS",
        ]
    )
    write_capture(
        lesson_id="db-2-2",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={
            "sqlalchemy-query.json": {
                "sql": sql,
                "parameters": list(parameters) if isinstance(parameters, (list, tuple)) else parameters,
                "meridian_rows": before,
            },
            "persistence-and-isolation.json": {
                "before_new_engine": before,
                "after_new_engine": after,
                "northstar_rows": hidden,
                "same_after_new_engine": before == after,
            },
        },
        key_values={
            "meridian_candidates": len(before),
            "northstar_candidates": len(hidden),
            "persisted_after_new_engine": before == after,
        },
    )


if __name__ == "__main__":
    main()

