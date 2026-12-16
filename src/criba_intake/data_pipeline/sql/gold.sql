CREATE OR REPLACE TABLE gold_metrics AS
SELECT
    tenant_id,
    company_name,
    CAST(corrected_at AS DATE) AS profile_date,
    count(*) AS profile_count,
    round(avg(years_experience), 2) AS average_years_experience,
    'fs8.gold.v1' AS product_version
FROM silver_stage
GROUP BY tenant_id, company_name, CAST(corrected_at AS DATE)
ORDER BY tenant_id, profile_date;

CREATE OR REPLACE TABLE gold_training AS
SELECT
    tenant_id,
    company_name,
    extraction_id,
    candidate_id,
    cv_redacted,
    corrected_profile,
    source_kind,
    source_ref,
    source_version,
    source_sha256,
    source_file,
    batch_id,
    corrected_at,
    'fs8.gold.training.v1' AS product_version
FROM silver_stage
ORDER BY tenant_id, extraction_id;
