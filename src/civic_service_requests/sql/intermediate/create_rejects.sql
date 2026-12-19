CREATE TABLE IF NOT EXISTS intermediate.rejects (
    window_start DATE NOT NULL,
    window_end DATE NOT NULL,
    build_run_id VARCHAR NOT NULL,
    source_run_id VARCHAR NOT NULL,
    page_path VARCHAR NOT NULL,
    row_number BIGINT NOT NULL,
    unique_key VARCHAR,
    reason VARCHAR NOT NULL
)
