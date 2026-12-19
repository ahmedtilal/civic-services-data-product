output "raw_bucket" {
  description = "Pass to the CLI as --bucket or CIVIC_RAW_BUCKET."
  value       = module.storage.name
}

output "image_repository" {
  description = "Tag the image as <this>/civic-data:<tag>."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${module.registry.repository_id}"
}

output "daily_job" {
  description = "Run it by hand with: gcloud run jobs execute <this> --region <region>."
  value       = module.job.job_name
}

output "runtime_service_account" {
  value = module.iam.email
}

output "github_workload_identity_provider" {
  description = "Set as the GCP_WORKLOAD_IDENTITY_PROVIDER repository variable."
  value       = module.github_actions.workload_identity_provider
}

output "github_planner_service_account" {
  description = "Set as the GCP_PLANNER_SERVICE_ACCOUNT repository variable."
  value       = module.github_actions.planner_service_account
}

output "github_deployer_service_account" {
  description = "Set as the GCP_DEPLOYER_SERVICE_ACCOUNT repository variable."
  value       = module.github_actions.deployer_service_account
}

output "github_publisher_service_account" {
  description = "Set as the GCP_PUBLISHER_SERVICE_ACCOUNT repository variable."
  value       = module.github_actions.publisher_service_account
}
