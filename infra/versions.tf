terraform {
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }

  # The bucket name is passed at init time (-backend-config), so it is never committed.
  backend "gcs" {
    prefix = "civic-services-data-product"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}
