locals {
  subject_prefix = coalesce(var.subject_prefix, "repo:${var.repository}")
  repo_principal = "principal://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/subject/${local.subject_prefix}"

  # Cloud permissions follow the workflow, not the person: each service account can be used only
  # by the jobs that need it.
  deployer_roles = [
    "roles/artifactregistry.admin",
    "roles/bigquery.admin",
    "roles/cloudscheduler.admin",
    "roles/iam.serviceAccountAdmin",
    "roles/iam.workloadIdentityPoolAdmin",
    "roles/iam.serviceAccountUser",
    "roles/resourcemanager.projectIamAdmin",
    "roles/run.admin",
    "roles/serviceusage.serviceUsageAdmin",
    "roles/storage.admin",
  ]
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github-actions"
  display_name              = "GitHub Actions"
}

# Jobs exchange their GitHub token for short-lived credentials, so there is no key to leak.
# The condition rejects tokens from any other repository.
resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub"
  attribute_condition                = "assertion.repository == \"${var.repository}\""

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
  }

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

# Plans pull requests and the plan that precedes an apply. It can read but not change anything.
resource "google_service_account" "planner" {
  account_id   = "github-planner"
  display_name = "GitHub Actions: terraform plan"
}

resource "google_service_account_iam_member" "planner" {
  service_account_id = google_service_account.planner.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.repository}"
}

resource "google_project_iam_member" "planner" {
  for_each = toset(["roles/viewer", "roles/iam.securityReviewer"])

  project = var.project_id
  role    = each.key
  member  = google_service_account.planner.member
}

resource "google_storage_bucket_iam_member" "planner_state" {
  bucket = var.state_bucket
  role   = "roles/storage.objectViewer"
  member = google_service_account.planner.member
}

# Applies. Only a job that runs in the protected environment can use it, so a person approves
# every apply.
resource "google_service_account" "deployer" {
  account_id   = "github-deployer"
  display_name = "GitHub Actions: terraform apply"
}

resource "google_service_account_iam_member" "deployer" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "${local.repo_principal}:environment:${var.apply_environment}"
}

resource "google_project_iam_member" "deployer" {
  for_each = toset(local.deployer_roles)

  project = var.project_id
  role    = each.key
  member  = google_service_account.deployer.member
}

resource "google_storage_bucket_iam_member" "deployer_state" {
  bucket = var.state_bucket
  role   = "roles/storage.objectAdmin"
  member = google_service_account.deployer.member
}

# Pushes release images. Only the release branch can use it, and it can write to one repository.
resource "google_service_account" "publisher" {
  account_id   = "github-publisher"
  display_name = "GitHub Actions: push images"
}

resource "google_service_account_iam_member" "publisher" {
  service_account_id = google_service_account.publisher.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "${local.repo_principal}:ref:refs/heads/${var.release_branch}"
}

resource "google_artifact_registry_repository_iam_member" "publisher" {
  location   = var.registry_location
  repository = var.registry_id
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.publisher.member
}
