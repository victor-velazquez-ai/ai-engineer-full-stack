CREATE OR REPLACE TEMP TABLE incoming_manifest (
    source_sha256 VARCHAR,
    source_file VARCHAR,
    ingested_at TIMESTAMPTZ,
    batch_id VARCHAR,
    record_count INTEGER
);

MERGE INTO ingestion_manifest AS current
USING incoming_manifest AS incoming
ON current.source_sha256 = incoming.source_sha256
WHEN NOT MATCHED THEN INSERT BY NAME;
