locals {
  # Named after the ports (docs/adr/0004-name-the-schemas-after-the-ports.md). The Python
  # package qualifies its SQL with the same names: change them together.
  datasets = {
    intermediate = "Intermediate layer: validated requests, rejects and scratch load tables."
    odp          = "Output port: the published snapshot and the consumer view civic_service_requests."
    audit        = "Quality reports, one row per publish attempt."
  }
}

resource "google_bigquery_dataset" "layer" {
  for_each = local.datasets

  dataset_id                 = "civic_services_${each.key}"
  description                = each.value
  location                   = var.location
  delete_contents_on_destroy = false
}
