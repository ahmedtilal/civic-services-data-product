CREATE TABLE IF NOT EXISTS civic_services_odp.service_requests_published (
    request_id STRING NOT NULL,
    created_at DATETIME NOT NULL,
    closed_at DATETIME,
    agency_code STRING,
    problem_category STRING,
    problem_detail STRING,
    status STRING,
    borough STRING,
    latitude FLOAT64,
    longitude FLOAT64,
    publish_run_id STRING NOT NULL,
    PRIMARY KEY (request_id) NOT ENFORCED
)
