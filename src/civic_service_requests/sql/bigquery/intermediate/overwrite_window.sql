-- Replaces the interval's rows and rejects in one transaction. The frames were loaded into
-- load_accepted and load_rejects first. A failure rolls everything back and is raised again.
DECLARE deleted INT64;
BEGIN
  BEGIN TRANSACTION;

  SET deleted = (
    SELECT COUNT(*) FROM civic_services_intermediate.service_requests
    WHERE created_at >= DATETIME(@window_start) AND created_at < DATETIME(@window_end)
  );

  DELETE FROM civic_services_intermediate.service_requests
  WHERE created_at >= DATETIME(@window_start) AND created_at < DATETIME(@window_end);

  -- Merge, so a request that moved here from another interval stays unique.
  MERGE civic_services_intermediate.service_requests AS target
  USING (
    -- The load job reads Parquet timestamps as TIMESTAMP; the tables hold naive DATETIME.
    SELECT request_id, DATETIME(created_at, 'UTC') AS created_at,
           DATETIME(closed_at, 'UTC') AS closed_at, agency_code, problem_category,
           problem_detail, status, borough, latitude, longitude, @source_run_id AS source_run_id
    FROM civic_services_intermediate.load_accepted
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
    source_run_id = source.source_run_id
  WHEN NOT MATCHED THEN INSERT (
    request_id, created_at, closed_at, agency_code, problem_category, problem_detail,
    status, borough, latitude, longitude, source_run_id
  ) VALUES (
    source.request_id, source.created_at, source.closed_at, source.agency_code,
    source.problem_category, source.problem_detail, source.status, source.borough,
    source.latitude, source.longitude, source.source_run_id
  );

  DELETE FROM civic_services_intermediate.rejects
  WHERE window_start = @window_start AND window_end = @window_end;

  INSERT INTO civic_services_intermediate.rejects
  SELECT @window_start, @window_end, @build_run_id, @source_run_id, page_path, row_number,
         unique_key, reason
  FROM civic_services_intermediate.load_rejects;

  COMMIT TRANSACTION;
EXCEPTION WHEN ERROR THEN
  ROLLBACK TRANSACTION;
  RAISE;
END;
SELECT deleted AS deleted;
