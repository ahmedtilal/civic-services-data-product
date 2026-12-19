resource "google_artifact_registry_repository" "images" {
  repository_id = "civic-data"
  description   = "Container images for the civic-data CLI."
  format        = "DOCKER"
  location      = var.location

  # A version tag always names the same image.
  docker_config {
    immutable_tags = true
  }
}
