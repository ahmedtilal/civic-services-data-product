-- The explicit column list keeps processing columns out of the contract.
CREATE OR REPLACE VIEW odp.civic_service_requests AS
SELECT request_id, created_at, closed_at, agency_code, problem_category, problem_detail,
       status, borough, latitude, longitude
FROM odp.service_requests_published
