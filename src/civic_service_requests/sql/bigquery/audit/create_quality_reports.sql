-- One row per publish attempt, kept for good. Counts only, never row content.
CREATE TABLE IF NOT EXISTS civic_services_audit.quality_reports (
    publish_run_id STRING NOT NULL,
    window_start DATE NOT NULL,
    window_end DATE NOT NULL,
    outcome STRING NOT NULL,
    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP() NOT NULL,
    row_count INT64 NOT NULL,
    rejected INT64 NOT NULL,
    failures JSON NOT NULL,
    null_rates JSON NOT NULL,
    new_statuses JSON NOT NULL,
    PRIMARY KEY (publish_run_id) NOT ENFORCED
)
