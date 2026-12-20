locals {
  raw_bucket_name = coalesce(var.raw_bucket_name, "${var.project_id}-civic-raw")
}

module "storage" {
  source = "./modules/storage"

  name     = local.raw_bucket_name
  location = var.region

  depends_on = [google_project_service.apis]
}

module "warehouse" {
  source = "./modules/warehouse"

  location = var.region

  depends_on = [google_project_service.apis]
}

module "registry" {
  source = "./modules/registry"

  location = var.region

  depends_on = [google_project_service.apis]
}

module "iam" {
  source = "./modules/iam"

  project_id  = var.project_id
  bucket_name = module.storage.name
  dataset_ids = module.warehouse.dataset_ids

  depends_on = [google_project_service.apis]
}

module "job" {
  source = "./modules/job"

  project_id              = var.project_id
  location                = var.region
  image                   = "${var.region}-docker.pkg.dev/${var.project_id}/${module.registry.repository_id}/civic-data:${var.image_tag}"
  runtime_service_account = module.iam.email
  schedule                = var.schedule
  time_zone               = var.schedule_time_zone
  timeout                 = var.job_timeout

  environment = {
    CIVIC_GCP_PROJECT  = var.project_id
    CIVIC_RAW_BUCKET   = module.storage.name
    CIVIC_GCP_LOCATION = var.region
    CIVIC_LOG_FORMAT   = "json"
    CIVIC_RETRIES      = tostring(var.daily_retries)
  }

  depends_on = [google_project_service.apis]
}

module "github_actions" {
  source = "./modules/github_actions"

  project_id        = var.project_id
  repository        = var.github_repository
  subject_prefix    = var.github_subject_prefix
  state_bucket      = var.state_bucket
  registry_location = module.registry.location
  registry_id       = module.registry.repository_id

  depends_on = [google_project_service.apis]
}
