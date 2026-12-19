SELECT count(*) FROM intermediate.service_requests
WHERE created_at >= $window_start AND created_at < $window_end
