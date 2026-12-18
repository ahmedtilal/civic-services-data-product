SELECT
    CAST(date_trunc('month', created_at) AS DATE) AS request_month,
    borough,
    COUNT(*) AS request_count
FROM products.civic_service_requests
GROUP BY request_month, borough
ORDER BY request_month, borough;
