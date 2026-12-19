variable "project_id" {
  type = string
}

variable "bucket_name" {
  description = "The raw bucket the account may create and read objects in."
  type        = string
}

variable "dataset_ids" {
  description = "Layer name to dataset ID. The account is Data Editor on each."
  type        = map(string)
}
