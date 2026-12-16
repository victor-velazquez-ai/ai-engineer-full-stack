from __future__ import annotations

import time

import psycopg

from criba_intake.db import database_url
from criba_intake.demos.db_common import capture_argument, write_capture


QUERY = """
SELECT id, candidate_id FROM applications
WHERE tenant_id = %s AND vacancy_id = %s
""".strip()


def _plan(connection: psycopg.Connection) -> dict:
    connection.execute("SET LOCAL enable_seqscan = off")
    return connection.execute(
        "EXPLAIN (FORMAT JSON) " + QUERY,
        ("meridian-logistics", "vac-meridian-ops-001"),
    ).fetchone()[0][0]["Plan"]


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    raw_url = database_url().replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(raw_url) as connection:
        connection.execute("DROP INDEX IF EXISTS ix_applications_tenant_vacancy")
        connection.commit()
        plan_before = _plan(connection)
        connection.commit()
        connection.execute(
            "CREATE INDEX ix_applications_tenant_vacancy ON applications (tenant_id, vacancy_id)"
        )
        connection.commit()
        plan_after = _plan(connection)
        connection.commit()

        before = connection.execute("SELECT count(*) FROM candidates").fetchone()[0]
        connection.commit()
        rolled_back_id = "cand-transaction-demo"
        try:
            connection.execute(
                """
                INSERT INTO candidates
                    (id, tenant_id, full_name, email, phone, location,
                     current_title, years_experience, skills)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    rolled_back_id,
                    "meridian-logistics",
                    "Caso Rollback",
                    "rollback@example.com",
                    "+1-202-555-0199",
                    "Austin, TX",
                    "Simulación transaccional",
                    1,
                    '["SQL"]',
                ),
            )
            raise RuntimeError("fallo docente después de la primera escritura")
        except RuntimeError:
            connection.rollback()
        after = connection.execute("SELECT count(*) FROM candidates").fetchone()[0]
        persisted = connection.execute(
            "SELECT count(*) FROM candidates WHERE id = %s", (rolled_back_id,)
        ).fetchone()[0]
    stdout = "\n".join(
        [
            "ÍNDICE + TRANSACCIÓN · EVIDENCIA REAL",
            f"Índice existente: {plan_before['Index Name']}",
            f"Índice dedicado: {plan_after['Index Name']}",
            "enable_seqscan = off sólo para hacer visible la forma del plan; no es benchmark",
            f"Rollback: candidatos antes {before} · después {after} · fila persistida {persisted}",
            "SIMULACIÓN DE FALLO · DATOS SINTÉTICOS",
        ]
    )
    write_capture(
        lesson_id="db-2-1",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={
            "explain.json": {
                "query": QUERY,
                "planner_setting": "enable_seqscan = off",
                "before_index": plan_before,
                "after_index": plan_after,
                "warning": "Se enseña la forma del plan; tres filas no son un benchmark.",
            },
            "rollback.json": {
                "label": "SIMULACIÓN DE FALLO",
                "candidates_before": before,
                "candidates_after": after,
                "rolled_back_row_count": persisted,
            },
        },
        key_values={
            "index_before": plan_before["Index Name"],
            "index_after": plan_after["Index Name"],
            "rollback_preserved_count": before == after,
        },
    )


if __name__ == "__main__":
    main()

