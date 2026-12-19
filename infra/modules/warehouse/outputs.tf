output "dataset_ids" {
  description = "Layer name to dataset ID."
  value       = { for layer, dataset in google_bigquery_dataset.layer : layer => dataset.dataset_id }
}
