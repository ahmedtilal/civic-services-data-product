SELECT count(*) FROM intermediate.rejects
WHERE window_start = $window_start AND window_end = $window_end
