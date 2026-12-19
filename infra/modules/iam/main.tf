# The pipeline's runtime account. It has no key.
resource "google_service_account" "runtime" {
  account_id   = "civic-data-runtime"
  display_name = "civic-data pipeline runtime"
}

# Create and read objects only. Without delete, a page cannot be replaced or removed.
resource "google_storage_bucket_iam_member" "raw" {
  for_each = toset(["roles/storage.objectCreator", "roles/storage.objectViewer"])

  bucket = var.bucket_name
  role   = each.key
  member = google_service_account.runtime.member
}

resource "google_bigquery_dataset_iam_member" "editor" {
  for_each = var.dataset_ids

  dataset_id = each.value
  role       = "roles/bigquery.dataEditor"
  member     = google_service_account.runtime.member
}

resource "google_project_iam_member" "jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = google_service_account.runtime.member
}
