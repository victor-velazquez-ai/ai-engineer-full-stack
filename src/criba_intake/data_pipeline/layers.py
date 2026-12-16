"""Canalización medallion de FS8; DuckDB se carga sólo al ejecutarla."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from criba_intake.data_pipeline.rules import failed_rule
from criba_intake.data_pipeline.storage import promote_directories


SQL_ROOT = Path(__file__).with_name("sql")
INGESTED_AT = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
BRONZE_COLUMNS = (
    "record_id",
    "tenant_id",
    "company_name",
    "extraction_id",
    "candidate_id",
    "full_name",
    "email",
    "phone",
    "raw_years_experience",
    "corrected_at",
    "cv_redacted",
    "corrected_profile",
    "source_kind",
    "source_ref",
    "source_version",
    "synthetic_label",
)
PUBLISHED_LAYERS = ("bronze", "silver", "quarantine", "gold")


def _read_sql(name: str) -> str:
    return (SQL_ROOT / name).read_text(encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sql_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace("'", "''")


def _records(path: Path) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def _batch_id(source_sha256: str) -> str:
    return f"batch-{source_sha256[:12]}"


def _insert_bronze(connection: Any, path: Path, source_sha256: str) -> int:
    records = _records(path)
    rows = [
        tuple(str(record.get(column, "")) for column in BRONZE_COLUMNS)
        + (source_sha256, path.name, INGESTED_AT, _batch_id(source_sha256))
        for record in records
    ]
    placeholders = ", ".join("?" for _ in range(len(BRONZE_COLUMNS) + 4))
    connection.executemany(f"INSERT INTO bronze_records VALUES ({placeholders})", rows)
    return len(rows)


def _quality_failures(connection: Any) -> None:
    connection.execute(
        "CREATE OR REPLACE TEMP TABLE quality_failures ("
        "record_id VARCHAR, source_sha256 VARCHAR, rule_id VARCHAR, reason VARCHAR)"
    )
    # Sólo las columnas que leen las reglas: `ingested_at` es TIMESTAMPTZ
    # y convertirlo a Python exige pytz, que no está en el lock.
    columns = ", ".join((*BRONZE_COLUMNS, "source_sha256"))
    result = connection.execute(f"SELECT {columns} FROM bronze_records ORDER BY record_id")
    names = [description[0] for description in result.description]
    failures = []
    for row in result.fetchall():
        record = dict(zip(names, row, strict=True))
        rule = failed_rule(record)
        if rule is not None:
            failures.append(
                (record["record_id"], record["source_sha256"], rule.rule_id, rule.reason)
            )
    if failures:
        connection.executemany(
            "INSERT INTO quality_failures VALUES (?, ?, ?, ?)", failures
        )


def _counts(connection: Any) -> dict[str, int]:
    counts = {
        "bronze": connection.execute("SELECT count(*) FROM bronze_records").fetchone()[0],
        "silver": connection.execute("SELECT count(*) FROM silver_stage").fetchone()[0],
        "quarantine": connection.execute(
            "SELECT count(*) FROM quarantine_stage"
        ).fetchone()[0],
    }
    counts["duplicates"] = counts["bronze"] - counts["silver"] - counts["quarantine"]
    counts["gold_metrics"] = connection.execute(
        "SELECT count(*) FROM gold_metrics"
    ).fetchone()[0]
    counts["gold_training"] = connection.execute(
        "SELECT count(*) FROM gold_training"
    ).fetchone()[0]
    return counts


def _validate(connection: Any, counts: dict[str, int]) -> None:
    if counts["bronze"] != counts["silver"] + counts["quarantine"] + counts["duplicates"]:
        raise ValueError("Las capas no reconcilian")
    if counts["duplicates"] < 0:
        raise ValueError("El conteo de duplicados no puede ser negativo")
    if counts["silver"] != counts["gold_training"]:
        raise ValueError("El producto de entrenamiento perdió filas de plata")
    duplicate_keys = connection.execute(
        "SELECT count(*) FROM ("
        "SELECT tenant_id, extraction_id FROM silver_stage "
        "GROUP BY tenant_id, extraction_id HAVING count(*) > 1)"
    ).fetchone()[0]
    nulls = connection.execute(
        "SELECT count(*) FROM silver_stage WHERE candidate_id IS NULL "
        "OR source_sha256 IS NULL OR source_file IS NULL OR batch_id IS NULL"
    ).fetchone()[0]
    direct_columns = {"full_name", "email", "phone"}
    for table in ("silver_stage", "gold_metrics", "gold_training"):
        columns = {
            row[1] for row in connection.execute(f"PRAGMA table_info('{table}')").fetchall()
        }
        if columns & direct_columns:
            raise ValueError(f"{table} conserva identificadores directos")
    leaked = connection.execute(
        "SELECT count(*) FROM gold_training WHERE "
        "regexp_matches(cv_redacted, '[^@[:space:]]+@[^@[:space:]]+') "
        "OR regexp_matches(corrected_profile, '[^@[:space:]]+@[^@[:space:]]+')"
    ).fetchone()[0]
    if duplicate_keys or nulls or leaked:
        raise ValueError("Fallaron unicidad, nulos o protección de identificadores")


def _prepare_staging(output_root: Path) -> Path:
    staging = output_root / ".staging-fs8"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    for layer in PUBLISHED_LAYERS:
        target = output_root / layer
        staged = staging / layer
        if layer == "bronze" and target.exists():
            shutil.copytree(target, staged)
        else:
            staged.mkdir()
    return staging


def _write_layers(connection: Any, staging: Path, new_sources: list[tuple[Path, str]]) -> None:
    for path, source_sha256 in new_sources:
        destination = staging / "bronze" / f"{path.stem}-{source_sha256[:12]}.parquet"
        connection.execute(
            "COPY (SELECT * FROM bronze_records WHERE source_sha256 = ?) "
            f"TO '{_sql_path(destination)}' (FORMAT parquet, COMPRESSION zstd)",
            [source_sha256],
        )
    connection.execute(
        f"COPY silver_stage TO '{_sql_path(staging / 'silver' / 'profiles.parquet')}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    connection.execute(
        f"COPY quarantine_stage TO '{_sql_path(staging / 'quarantine' / 'records.parquet')}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    connection.execute(
        f"COPY gold_metrics TO '{_sql_path(staging / 'gold' / 'metrics.parquet')}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    connection.execute(
        f"COPY gold_training TO '{_sql_path(staging / 'gold' / 'training.parquet')}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )


def _merge_manifest(connection: Any, new_sources: list[tuple[Path, str]]) -> None:
    sql = _read_sql("manifest.sql")
    create, merge_body = sql.split("MERGE INTO", 1)
    connection.execute(create)
    rows = [
        (
            source_sha256,
            path.name,
            INGESTED_AT,
            _batch_id(source_sha256),
            len(_records(path)),
        )
        for path, source_sha256 in new_sources
    ]
    if rows:
        connection.executemany("INSERT INTO incoming_manifest VALUES (?, ?, ?, ?, ?)", rows)
    connection.execute("MERGE INTO" + merge_body)


def _write_manifest_json(connection: Any, output_root: Path) -> None:
    rows = connection.execute(
        "SELECT source_sha256, source_file, batch_id, record_count "
        "FROM ingestion_manifest ORDER BY source_sha256"
    ).fetchall()
    document = {
        "label": "DATOS SINTÉTICOS · CASO FICTICIO",
        "version": "fs8.manifest.v1",
        "files": [
            {
                "source_sha256": row[0],
                "source_file": row[1],
                "batch_id": row[2],
                "record_count": row[3],
            }
            for row in rows
        ],
    }
    temporary = output_root / ".manifest.json.tmp"
    temporary.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temporary.replace(output_root / "manifest.json")


def output_hashes(output_root: Path) -> dict[str, str]:
    """Hash de salidas publicadas; la base de trabajo no es parte del producto."""
    paths = [output_root / "manifest.json"]
    for layer in PUBLISHED_LAYERS:
        paths.extend(sorted((output_root / layer).glob("*.parquet")))
    return {
        path.relative_to(output_root).as_posix(): _sha256(path)
        for path in paths
        if path.is_file()
    }


def run_pipeline(source_paths: Iterable[Path], output_root: Path) -> dict[str, object]:
    """Carga archivos no vistos y publica plata/oro sólo tras sus comprobaciones."""
    import duckdb

    output_root.mkdir(parents=True, exist_ok=True)
    database = output_root / "fs8.duckdb"
    connection = duckdb.connect(str(database))
    staging: Path | None = None
    try:
        connection.execute(_read_sql("bronze.sql"))
        seen = {
            row[0]
            for row in connection.execute(
                "SELECT source_sha256 FROM ingestion_manifest"
            ).fetchall()
        }
        sources = [(path, _sha256(path)) for path in sorted(source_paths)]
        new_sources = [(path, digest) for path, digest in sources if digest not in seen]
        connection.execute("BEGIN TRANSACTION")
        for path, source_sha256 in new_sources:
            _insert_bronze(connection, path, source_sha256)
        _quality_failures(connection)
        connection.execute(_read_sql("silver.sql"))
        connection.execute(_read_sql("gold.sql"))
        counts = _counts(connection)
        _validate(connection, counts)
        _merge_manifest(connection, new_sources)
        staging = _prepare_staging(output_root)
        _write_layers(connection, staging, new_sources)
        promote_directories(
            (staging / layer, output_root / layer) for layer in PUBLISHED_LAYERS
        )
        connection.execute("COMMIT")
        _write_manifest_json(connection, output_root)
        staging.rmdir()
        return {
            "label": "DATOS SINTÉTICOS · CASO FICTICIO",
            "new_files": len(new_sources),
            "counts": counts,
            "hashes": output_hashes(output_root),
        }
    except BaseException:
        try:
            connection.execute("ROLLBACK")
        except Exception:
            pass
        if staging is not None and staging.exists():
            shutil.rmtree(staging)
        raise
    finally:
        connection.close()


def run_bronze_silver(source_paths: Iterable[Path], output_root: Path) -> dict[str, int]:
    """Compatibilidad del checkpoint dat-s1: devuelve sólo los conteos de capas."""
    report = run_pipeline(source_paths, output_root)
    counts = report["counts"]
    assert isinstance(counts, dict)
    return {
        key: int(counts[key])
        for key in ("bronze", "silver", "quarantine", "duplicates")
    }
