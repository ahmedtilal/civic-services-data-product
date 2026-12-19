-- Replaces the interval in one transaction. The rows were loaded into
-- civic_services_intermediate.load_published_rows first, which keeps scratch tables out of
-- the consumer dataset. A failure rolls everything back and is raised again.
DECLARE deleted INT64;
BEGIN
  BEGIN TRANSACTION;

  SET deleted = (
    SELECT COUNT(*) FROM civic_services_odp.service_requests_published
    WHERE created_at >= DATETIME(@window_start) AND created_at < DATETIME(@window_end)
  );

  DELETE FROM civic_services_odp.service_requests_published
  WHERE created_at >= DATETIME(@window_start) AND created_at < DATETIME(@window_end);

  -- Merge, so a request that moved here from another interval stays unique.
  MERGE civic_services_odp.service_requests_published AS target
  USING (
    -- The load job reads Parquet timestamps as TIMESTAMP; the tables hold naive DATETIME.
    SELECT request_id, DATETIME(created_at, 'UTC') AS created_at,
           DATETIME(closed_at, 'UTC') AS closed_at, agency_code, problem_category,
           problem_detail, status, borough, latitude, longitude, @publish_run_id AS publish_run_id
    FROM civic_services_intermediate.load_published_rows
  ) AS source
  ON target.request_id = source.request_id
  WHEN MATCHED THEN UPDATE SET
    created_at = source.created_at,
    closed_at = source.closed_at,
    agency_code = source.agency_code,
    problem_category = source.problem_category,
    problem_detail = source.problem_detail,
    status = source.status,
    borough = source.borough,
    latitude = source.latitude,
    longitude = source.longitude,
    publish_run_id = source.publish_run_id
  WHEN NOT MATCHED THEN INSERT (
    request_id, created_at, closed_at, agency_code, problem_category, problem_detail,
    status, borough, latitude, longitude, publish_run_id
  ) VALUES (
    source.request_id, source.created_at, source.closed_at, source.agency_code,
    source.problem_category, source.problem_detail, source.status, source.borough,
    source.latitude, source.longitude, source.publish_run_id
  );

  COMMIT TRANSACTION;
EXCEPTION WHEN ERROR THEN
  ROLLBACK TRANSACTION;
  RAISE;
END;
SELECT deleted AS deleted;
