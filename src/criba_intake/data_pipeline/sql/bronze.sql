CREATE TABLE IF NOT EXISTS bronze_records (
    record_id VARCHAR NOT NULL,
    tenant_id VARCHAR NOT NULL,
    company_name VARCHAR NOT NULL,
    extraction_id VARCHAR NOT NULL,
    candidate_id VARCHAR NOT NULL,
    full_name VARCHAR,
    email VARCHAR,
    phone VARCHAR,
    raw_years_experience VARCHAR,
    corrected_at VARCHAR,
    cv_redacted VARCHAR,
    corrected_profile VARCHAR,
    source_kind VARCHAR,
    source_ref VARCHAR,
    source_version VARCHAR,
    synthetic_label VARCHAR,
    source_sha256 VARCHAR NOT NULL,
    source_file VARCHAR NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL,
    batch_id VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS ingestion_manifest (
    source_sha256 VARCHAR PRIMARY KEY,
    source_file VARCHAR NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL,
    batch_id VARCHAR NOT NULL,
    record_count INTEGER NOT NULL
);
