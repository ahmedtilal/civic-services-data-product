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
