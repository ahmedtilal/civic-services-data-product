# Raw source pages and manifests. Pages are never rewritten or deleted, so there is no
# versioning or lifecycle rule, and the runtime account can create but not overwrite.
resource "google_storage_bucket" "raw" {
  name                        = var.name
  location                    = var.location
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
}
