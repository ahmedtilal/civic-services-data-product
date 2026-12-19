-- Upsert, so a request that moved here from another interval stays unique.
INSERT INTO odp.service_requests_published
SELECT request_id, created_at, closed_at, agency_code, problem_category, problem_detail,
       status, borough, latitude, longitude, $publish_run_id
FROM read_parquet($rows_file)
ON CONFLICT (request_id) DO UPDATE SET
    created_at = excluded.created_at,
    closed_at = excluded.closed_at,
    agency_code = excluded.agency_code,
    problem_category = excluded.problem_category,
    problem_detail = excluded.problem_detail,
    status = excluded.status,
    borough = excluded.borough,
    latitude = excluded.latitude,
    longitude = excluded.longitude,
    publish_run_id = excluded.publish_run_id
