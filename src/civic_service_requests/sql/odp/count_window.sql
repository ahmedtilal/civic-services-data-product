SELECT count(*) FROM odp.service_requests_published
WHERE created_at >= $window_start AND created_at < $window_end
