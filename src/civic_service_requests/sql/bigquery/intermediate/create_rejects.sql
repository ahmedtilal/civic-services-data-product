CREATE TABLE IF NOT EXISTS civic_services_intermediate.rejects (
    window_start DATE NOT NULL,
    window_end DATE NOT NULL,
    build_run_id STRING NOT NULL,
    source_run_id STRING NOT NULL,
    page_path STRING NOT NULL,
    row_number INT64 NOT NULL,
    unique_key STRING,
    reason STRING NOT NULL
)
