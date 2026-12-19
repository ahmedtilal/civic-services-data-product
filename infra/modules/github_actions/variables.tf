variable "project_id" {
  type = string
}

variable "repository" {
  description = "GitHub repository allowed to authenticate, as owner/name."
  type        = string
}

variable "subject_prefix" {
  description = "Start of the token's sub claim. Null means repo:<repository>. A repository that uses immutable subjects needs the value from the GitHub API (see infra/README.md)."
  type        = string
  default     = null
}

variable "state_bucket" {
  description = "The Terraform state bucket, which the plan and apply accounts read."
  type        = string
}

variable "registry_location" {
  type = string
}

variable "registry_id" {
  type = string
}

variable "apply_environment" {
  description = "The GitHub environment whose jobs may apply. Give it required reviewers."
  type        = string
  default     = "production"
}

variable "release_branch" {
  type    = string
  default = "master"
}
