-- One row per publish attempt, kept for good. Counts only, never row content.
CREATE TABLE IF NOT EXISTS audit.quality_reports (
    publish_run_id VARCHAR PRIMARY KEY,
    window_start DATE NOT NULL,
    window_end DATE NOT NULL,
    outcome VARCHAR NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp,
    row_count BIGINT NOT NULL,
    rejected BIGINT NOT NULL,
    failures JSON NOT NULL,
    null_rates JSON NOT NULL,
    new_statuses JSON NOT NULL
)
