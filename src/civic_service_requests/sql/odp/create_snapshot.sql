CREATE TABLE IF NOT EXISTS odp.service_requests_published (
    request_id VARCHAR PRIMARY KEY,
    created_at TIMESTAMP NOT NULL,
    closed_at TIMESTAMP,
    agency_code VARCHAR,
    problem_category VARCHAR,
    problem_detail VARCHAR,
    status VARCHAR,
    borough VARCHAR,
    latitude DOUBLE,
    longitude DOUBLE,
    publish_run_id VARCHAR NOT NULL
)
