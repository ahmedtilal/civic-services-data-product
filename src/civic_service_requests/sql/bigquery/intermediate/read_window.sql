SELECT request_id, created_at, closed_at, agency_code, problem_category, problem_detail,
       status, borough, latitude, longitude
FROM civic_services_intermediate.service_requests
WHERE created_at >= DATETIME(@window_start) AND created_at < DATETIME(@window_end)
ORDER BY request_id
