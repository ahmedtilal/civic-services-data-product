INSERT INTO audit.quality_reports
    (publish_run_id, window_start, window_end, outcome, row_count, rejected, failures,
     null_rates, new_statuses)
VALUES
    ($publish_run_id, $window_start, $window_end, $outcome, $row_count, $rejected, $failures,
     $null_rates, $new_statuses)
