locals {
  job_name = "civic-data-daily"
}

# One task per execution and no automatic retry: a failed run stays failed and visible, and a
# person reruns the window (see docs/operations.md).
resource "google_cloud_run_v2_job" "daily" {
  name                = local.job_name
  location            = var.location
  deletion_protection = false

  template {
    task_count = 1

    template {
      service_account = var.runtime_service_account
      max_retries     = 0
      timeout         = var.timeout

      containers {
        image = var.image
        args  = ["run-daily", "--backend", "gcp"]

        dynamic "env" {
          for_each = var.environment
          content {
            name  = env.key
            value = env.value
          }
        }
      }
    }
  }
}

# The scheduler starts the job with its own account, which may do nothing else.
resource "google_service_account" "invoker" {
  account_id   = "civic-data-scheduler"
  display_name = "civic-data scheduler (starts the daily job)"
}

resource "google_cloud_run_v2_job_iam_member" "invoker" {
  project  = google_cloud_run_v2_job.daily.project
  location = google_cloud_run_v2_job.daily.location
  name     = google_cloud_run_v2_job.daily.name
  role     = "roles/run.invoker"
  member   = google_service_account.invoker.member
}

resource "google_cloud_scheduler_job" "daily" {
  name      = local.job_name
  region    = var.location
  schedule  = var.schedule
  time_zone = var.time_zone

  # A start request that fails is retried a few times; a run that started is never retried.
  retry_config {
    retry_count = 3
  }

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.location}/jobs/${local.job_name}:run"

    oauth_token {
      service_account_email = google_service_account.invoker.email
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.invoker]
}
