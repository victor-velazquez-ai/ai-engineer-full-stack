from __future__ import annotations

import time

import psycopg

from criba_intake.db import database_url
from criba_intake.demos.db_common import capture_argument, write_capture


SQL = """
SELECT full_name, current_title, years_experience
FROM candidates
WHERE tenant_id = %s AND years_experience >= %s
ORDER BY years_experience DESC, full_name
""".strip()


def main() -> None:
    started = time.perf_counter_ns()
    capture_dir = capture_argument()
    parameters = ("meridian-logistics", 4)
    raw_url = database_url().replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(raw_url) as connection:
        rows = [
            {"full_name": row[0], "current_title": row[1], "years_experience": row[2]}
            for row in connection.execute(SQL, parameters)
        ]
    stdout = "\n".join(
        [
            "SELECT + WHERE + ORDER BY · CONSULTA REAL PARAMETRIZADA",
            "tenant_id = $1 · years_experience >= $2",
            *[
                f"{row['full_name']} · {row['years_experience']} años · {row['current_title']}"
                for row in rows
            ],
            "2 filas · DATOS SINTÉTICOS",
        ]
    )
    write_capture(
        lesson_id="db-1-3",
        capture_dir=capture_dir,
        started_ns=started,
        stdout=stdout,
        artifacts={
            "query-result.json": {
                "sql": SQL,
                "parameter_names": ["tenant_id", "minimum_years"],
                "parameters": list(parameters),
                "rows": rows,
            }
        },
        key_values={"tenant": parameters[0], "minimum_years": parameters[1], "row_count": len(rows)},
    )


if __name__ == "__main__":
    main()

