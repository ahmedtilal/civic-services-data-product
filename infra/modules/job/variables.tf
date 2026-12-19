variable "project_id" {
  type = string
}

variable "location" {
  description = "Region of the job and its schedule."
  type        = string
}

variable "image" {
  description = "Full image reference, including the version tag."
  type        = string
}

variable "runtime_service_account" {
  description = "Email of the account the job runs as."
  type        = string
}

variable "environment" {
  description = "Environment variables for the CLI, such as CIVIC_RAW_BUCKET."
  type        = map(string)
}

variable "schedule" {
  description = "Cron schedule for the daily run. Proposed value, not a freshness commitment."
  type        = string
}

variable "time_zone" {
  type = string
}

variable "timeout" {
  description = "Longest the task may run, as seconds with an s suffix."
  type        = string
}
