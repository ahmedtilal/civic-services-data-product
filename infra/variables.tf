variable "project_id" {
  description = "Google Cloud project ID. Set it in an untracked terraform.tfvars file."
  type        = string
}

variable "region" {
  description = "Location of the bucket, datasets and registry. Keep them together."
  type        = string
  default     = "europe-west2"
}

variable "github_repository" {
  description = "GitHub repository whose workflows may deploy, as owner/name."
  type        = string
}

variable "github_subject_prefix" {
  description = "Start of the GitHub token's sub claim, if the repository customizes it. Leave unset for repo:<github_repository>."
  type        = string
  default     = null
}

variable "state_bucket" {
  description = "The Terraform state bucket (the same one passed to init). Workflows read and write state there."
  type        = string
}

variable "raw_bucket_name" {
  description = "Raw bucket name. Defaults to <project_id>-civic-raw; bucket names are global."
  type        = string
  default     = null
}

variable "image_tag" {
  description = "Version tag of the civic-data image the daily job runs. The workflows read it from pyproject.toml."
  type        = string
}

variable "schedule" {
  description = "Cron schedule of the daily job. A proposed time, not a freshness commitment."
  type        = string
  default     = "0 6 * * *"
}

variable "schedule_time_zone" {
  type    = string
  default = "Etc/UTC"
}

variable "job_timeout" {
  description = "Longest one run may take. A proposed limit until run times are measured."
  type        = string
  default     = "3600s"
}

variable "daily_retries" {
  description = "Retries per source page in the daily job (0–10). This does not retry a Cloud Run task."
  type        = number
  default     = 0

  validation {
    condition     = var.daily_retries >= 0 && var.daily_retries <= 10 && floor(var.daily_retries) == var.daily_retries
    error_message = "daily_retries must be a whole number from 0 through 10."
  }
}
