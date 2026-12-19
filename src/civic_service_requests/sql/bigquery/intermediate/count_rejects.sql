SELECT COUNT(*) AS rejected FROM civic_services_intermediate.rejects
WHERE window_start = @window_start AND window_end = @window_end
