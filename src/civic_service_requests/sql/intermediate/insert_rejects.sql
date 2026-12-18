INSERT INTO intermediate.rejects
SELECT $window_start, $window_end, $build_run_id, $source_run_id, page_path, row_number,
       unique_key, reason
FROM read_parquet($rejects_file)
