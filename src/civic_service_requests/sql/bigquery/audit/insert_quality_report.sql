INSERT INTO civic_services_audit.quality_reports
    (publish_run_id, window_start, window_end, outcome, row_count, rejected, failures,
     null_rates, new_statuses)
VALUES
    (@publish_run_id, @window_start, @window_end, @outcome, @row_count, @rejected,
     PARSE_JSON(@failures), PARSE_JSON(@null_rates), PARSE_JSON(@new_statuses))
