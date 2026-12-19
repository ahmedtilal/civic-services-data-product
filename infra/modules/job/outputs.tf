output "job_name" {
  value = google_cloud_run_v2_job.daily.name
}

output "scheduler_service_account" {
  value = google_service_account.invoker.email
}
