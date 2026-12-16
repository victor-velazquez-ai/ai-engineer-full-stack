from __future__ import annotations

import time

import psycopg
from psycopg.rows import dict_row

from criba_intake.db import database_url
from criba_intake.demos.db_common import capture_argument, write_capture


JOIN_SQL = """
SELECT a.id AS application_id, a.candidate_id, a.vacancy_id,
       c.full_name, v.title AS vacancy_title
FROM applications AS a
INNER JOIN candidates AS c
  ON c.id = a.candidate_id AND c.tenant_id = a.tenant_id
INNER JOIN vacancies AS v
  ON v.id = a.vacancy_id AND v.tenant_id = a.tenant_id
WHERE a.tenant_id = %s
ORDER BY c.full_name
""".strip()


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    raw_url = database_url().replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(raw_url, row_factory=dict_row) as connection:
        application_rows = list(
            connection.execute(
                "SELECT id, candidate_id, vacancy_id FROM applications WHERE tenant_id = %s ORDER BY id",
                ("meridian-logistics",),
            )
        )
        candidate_rows = list(
            connection.execute(
                "SELECT id, full_name FROM candidates WHERE tenant_id = %s ORDER BY id",
                ("meridian-logistics",),
            )
        )
        vacancy_rows = list(
            connection.execute(
                "SELECT id, title FROM vacancies WHERE tenant_id = %s ORDER BY id",
                ("meridian-logistics",),
            )
        )
        joined = list(connection.execute(JOIN_SQL, ("meridian-logistics",)))
        costs = list(
            connection.execute(
                """
                SELECT tenant_id, sum(cost_usd) AS cost_usd
                FROM extractions GROUP BY tenant_id ORDER BY tenant_id
                """
            )
        )
    stdout = "\n".join(
        [
            "JOIN + GROUP BY · RESULTADOS REALES",
            *[f"{row['full_name']} → {row['vacancy_title']}" for row in joined],
            *[f"{row['tenant_id']} · US${row['cost_usd']}" for row in costs],
            "DATOS SINTÉTICOS · CASO FICTICIO",
        ]
    )
    write_capture(
        lesson_id="db-1-4",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={
            "p13-join-rows.json": {
                "label": "DATOS SINTÉTICOS · CASO FICTICIO",
                "source_rows": {
                    "applications": application_rows,
                    "candidates": candidate_rows,
                    "vacancies": vacancy_rows,
                },
                "join_sql": JOIN_SQL,
                "join_result": joined,
            },
            "cost-by-tenant.json": costs,
        },
        key_values={
            "join_rows": len(joined),
            "meridian_cost_usd": next(str(row["cost_usd"]) for row in costs if row["tenant_id"] == "meridian-logistics"),
            "northstar_cost_usd": next(str(row["cost_usd"]) for row in costs if row["tenant_id"] == "northstar-health"),
        },
    )


if __name__ == "__main__":
    main()

