import json
from pathlib import Path

import duckdb
import pytest

from scripts.generate_fs8_raw import build_records, generate
from criba_intake.data_pipeline import layers
from criba_intake.data_pipeline.layers import run_pipeline


pytestmark = pytest.mark.data
DIRECT_IDENTIFIERS = {"full_name", "email", "phone"}


def _run(tmp_path: Path) -> tuple[list[Path], Path, dict[str, object]]:
    raw = generate(tmp_path / "raw")
    output = tmp_path / "output"
    return raw, output, run_pipeline(raw, output)


def test_esquema_conteos_calidad_y_reconciliacion(tmp_path: Path) -> None:
    _raw, output, report = _run(tmp_path)
    assert report["new_files"] == 2
    assert report["counts"] == {
        "bronze": 24,
        "silver": 18,
        "quarantine": 4,
        "duplicates": 2,
        "gold_metrics": 17,
        "gold_training": 18,
    }
    assert len(list((output / "bronze").glob("*.parquet"))) == 2
    assert (output / "silver" / "profiles.parquet").is_file()
    assert (output / "quarantine" / "records.parquet").is_file()

    connection = duckdb.connect(str(output / "fs8.duckdb"), read_only=True)
    try:
        bronze_columns = {
            row[1] for row in connection.execute("PRAGMA table_info('bronze_records')").fetchall()
        }
        silver_columns = {
            row[1] for row in connection.execute("PRAGMA table_info('silver_stage')").fetchall()
        }
        assert {"source_sha256", "source_file", "ingested_at", "batch_id"} <= bronze_columns
        assert DIRECT_IDENTIFIERS.isdisjoint(silver_columns)
        assert "candidate_id" in silver_columns
        assert connection.execute(
            "SELECT count(DISTINCT tenant_id || ':' || extraction_id) FROM silver_stage"
        ).fetchone()[0] == 18
        assert connection.execute(
            "SELECT count(*) FROM quarantine_stage WHERE rule_id = 'email_valid'"
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT count(*) FROM silver_stage WHERE candidate_id IS NULL "
            "OR source_sha256 IS NULL OR source_file IS NULL OR batch_id IS NULL"
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_oro_no_tiene_identificadores_y_conserva_procedencia(tmp_path: Path) -> None:
    _raw, output, _report = _run(tmp_path)
    connection = duckdb.connect(str(output / "fs8.duckdb"), read_only=True)
    try:
        for table in ("gold_metrics", "gold_training"):
            columns = {
                row[1] for row in connection.execute(f"PRAGMA table_info('{table}')").fetchall()
            }
            assert DIRECT_IDENTIFIERS.isdisjoint(columns)
        training = {
            row[1] for row in connection.execute("PRAGMA table_info('gold_training')").fetchall()
        }
        assert {
            "candidate_id",
            "cv_redacted",
            "corrected_profile",
            "source_ref",
            "source_version",
            "source_sha256",
            "product_version",
        } <= training
        assert connection.execute(
            "SELECT count(*) FROM gold_training WHERE source_ref IS NULL "
            "OR source_version IS NULL OR product_version IS NULL"
        ).fetchone()[0] == 0
    finally:
        connection.close()


def test_segunda_corrida_es_idempotente_y_merge_registra_archivos(tmp_path: Path) -> None:
    raw, output, first = _run(tmp_path)
    second = run_pipeline(raw, output)

    assert second["new_files"] == 0
    assert second["counts"] == first["counts"]
    assert second["hashes"] == first["hashes"]
    assert "MERGE INTO ingestion_manifest" in (
        Path(__file__).resolve().parents[2]
        / "src/criba_intake/data_pipeline/sql/manifest.sql"
    ).read_text(encoding="utf-8")
    connection = duckdb.connect(str(output / "fs8.duckdb"), read_only=True)
    try:
        assert connection.execute("SELECT count(*) FROM ingestion_manifest").fetchone()[0] == 2
        assert connection.execute("SELECT sum(record_count) FROM ingestion_manifest").fetchone()[0] == 24
    finally:
        connection.close()


def test_lote_nuevo_suma_un_archivo_y_un_perfil(tmp_path: Path) -> None:
    raw, output, _first = _run(tmp_path)
    record = dict(build_records()[0])
    record.update(
        record_id="fs8-new-01",
        extraction_id="ext-fs8-new-01",
        candidate_id="cand-fs8-new-01",
        email="nuevo@example.com",
        corrected_at="2026-12-16T18:00:00+00:00",
    )
    new_path = tmp_path / "raw" / "batch-c.jsonl"
    new_path.write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    report = run_pipeline([*raw, new_path], output)

    assert report["new_files"] == 1
    assert report["counts"]["bronze"] == 25
    assert report["counts"]["silver"] == 19
    assert report["counts"]["gold_training"] == 19
    assert len(list((output / "bronze").glob("*.parquet"))) == 3
    assert run_pipeline([*raw, new_path], output)["new_files"] == 0


def test_fallo_de_comprobacion_no_promueve_capas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw, output, first = _run(tmp_path)
    before = first["hashes"]

    def reject(_connection: object, _counts: object) -> None:
        raise ValueError("comprobación deliberada")

    monkeypatch.setattr(layers, "_validate", reject)
    with pytest.raises(ValueError, match="deliberada"):
        run_pipeline(raw, output)
    assert layers.output_hashes(output) == before


def test_sql_declara_try_cast_qualify_desempate_y_productos() -> None:
    sql_root = Path(__file__).resolve().parents[2] / "src/criba_intake/data_pipeline/sql"
    silver = (sql_root / "silver.sql").read_text(encoding="utf-8")
    gold = (sql_root / "gold.sql").read_text(encoding="utf-8")

    assert "TRY_CAST" in silver
    assert "QUALIFY row_number() OVER" in silver
    assert "ORDER BY corrected_at DESC, ingested_at DESC, source_file DESC, record_id DESC" in silver
    assert "GROUP BY tenant_id, company_name" in gold
    assert "gold_training" in gold
