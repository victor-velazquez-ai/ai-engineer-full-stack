CREATE OR REPLACE TEMP TABLE typed_records AS
SELECT
    record_id,
    tenant_id,
    company_name,
    extraction_id,
    candidate_id,
    TRY_CAST(raw_years_experience AS INTEGER) AS years_experience,
    TRY_CAST(corrected_at AS TIMESTAMPTZ) AS corrected_at,
    cv_redacted,
    corrected_profile,
    source_kind,
    source_ref,
    source_version,
    source_sha256,
    source_file,
    ingested_at,
    batch_id
FROM bronze_records;

CREATE OR REPLACE TABLE silver_stage AS
SELECT typed_records.*
FROM typed_records
LEFT JOIN quality_failures USING (record_id, source_sha256)
WHERE quality_failures.record_id IS NULL
  AND years_experience IS NOT NULL
  AND corrected_at IS NOT NULL
QUALIFY row_number() OVER (
    PARTITION BY tenant_id, extraction_id
    ORDER BY corrected_at DESC, ingested_at DESC, source_file DESC, record_id DESC
) = 1
-- Orden explícito: sin él, cada corrida puede escribir otro Parquet con las mismas filas.
ORDER BY tenant_id, extraction_id;

CREATE OR REPLACE TABLE quarantine_stage AS
SELECT
    bronze_records.*,
    quality_failures.rule_id,
    quality_failures.reason
FROM bronze_records
JOIN quality_failures USING (record_id, source_sha256)
ORDER BY record_id, source_sha256;
