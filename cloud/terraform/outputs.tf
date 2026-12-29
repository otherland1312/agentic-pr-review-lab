output "project" { value = var.project }
output "region" { value = var.region }
output "cluster" { value = var.cluster_enabled ? google_container_cluster.lab[0].name : null }
output "bucket" { value = var.cluster_enabled ? google_storage_bucket.trees[0].name : null }
output "runner_image" { value = "${var.region}-docker.pkg.dev/${var.project}/${google_artifact_registry_repository.lab.repository_id}/runner:dev" }
output "bq_results_table" { value = "${local.results}.${google_bigquery_table.results.table_id}" }
output "bq_prep_table" { value = "${local.results}.${google_bigquery_table.preps.table_id}" }
