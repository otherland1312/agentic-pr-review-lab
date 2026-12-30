# Cloud setup for the test jobs of the lab.
# Always there (cheap): APIs, results dataset, image registry, node service account, budget alert.
# Only while cluster_enabled = true (costs money): network with NAT, DNS zone, Autopilot cluster, tree bucket.

data "google_project" "this" {}

locals {
  on      = var.cluster_enabled ? 1 : 0
  pool    = "${var.project}.svc.id.goog"
  ksa     = "principal://iam.googleapis.com/projects/${data.google_project.this.number}/locations/global/workloadIdentityPools/${local.pool}/subject/ns/lab/sa"
  bucket  = "${var.project}-lab-trees"
  results = "${var.project}.${google_bigquery_dataset.lab.dataset_id}"
}

resource "google_project_service" "api" {
  for_each = toset(["container.googleapis.com", "compute.googleapis.com", "artifactregistry.googleapis.com", "storage.googleapis.com",
  "bigquery.googleapis.com", "dns.googleapis.com", "billingbudgets.googleapis.com", "iam.googleapis.com"])
  service            = each.value
  disable_on_destroy = false
}

# ---------- always there ----------

resource "google_bigquery_dataset" "lab" {
  dataset_id                 = "lab"
  location                   = var.region
  delete_contents_on_destroy = true
  depends_on                 = [google_project_service.api]
}

resource "google_bigquery_table" "results" {
  dataset_id          = google_bigquery_dataset.lab.dataset_id
  table_id            = "test_runs"
  schema              = file("${path.module}/../bigquery/test_runs.schema.json")
  deletion_protection = false
  time_partitioning {
    type  = "DAY"
    field = "recorded_at"
  }
}

resource "google_bigquery_table" "preps" {
  dataset_id          = google_bigquery_dataset.lab.dataset_id
  table_id            = "preps"
  schema              = file("${path.module}/../bigquery/preps.schema.json")
  deletion_protection = false
}

resource "google_artifact_registry_repository" "lab" {
  repository_id = "lab"
  location      = var.region
  format        = "DOCKER"
  cleanup_policies {
    id     = "keep-3"
    action = "KEEP"
    most_recent_versions { keep_count = 3 }
  }
  depends_on = [google_project_service.api]
}

resource "google_service_account" "nodes" {
  account_id   = "lab-nodes"
  display_name = "Lab cluster nodes (logs, metrics, image pull)"
  depends_on   = [google_project_service.api] # the IAM API must be on before the first account
}

resource "google_project_iam_member" "nodes" {
  for_each = toset(["roles/logging.logWriter", "roles/monitoring.metricWriter", "roles/monitoring.viewer",
  "roles/stackdriver.resourceMetadata.writer", "roles/autoscaling.metricsWriter"])
  project = var.project
  role    = each.value
  member  = "serviceAccount:${google_service_account.nodes.email}"
}

resource "google_artifact_registry_repository_iam_member" "nodes_pull" {
  repository = google_artifact_registry_repository.lab.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.nodes.email}"
}

resource "google_billing_budget" "lab" {
  billing_account = var.billing_account
  display_name    = "agentic-pr-review-lab"
  budget_filter { projects = ["projects/${data.google_project.this.number}"] }
  amount {
    specified_amount {
      currency_code = var.budget_currency
      units         = tostring(var.budget_amount)
    }
  }
  threshold_rules { threshold_percent = 0.5 }
  threshold_rules { threshold_percent = 0.9 }
  threshold_rules { threshold_percent = 1.0 }
  depends_on = [google_project_service.api]
}

# ---------- only while cluster_enabled ----------

resource "google_compute_network" "lab" {
  count                   = local.on
  name                    = "lab"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.api]
}

resource "google_compute_subnetwork" "lab" {
  count                    = local.on
  name                     = "lab"
  network                  = google_compute_network.lab[0].id
  region                   = var.region
  ip_cidr_range            = "10.10.0.0/20"
  private_ip_google_access = true # stage jobs reach Cloud Storage without NAT
}

# Internet for the prep jobs only (the network rules in the cluster block it for all other pods).
resource "google_compute_router" "lab" {
  count   = local.on
  name    = "lab"
  network = google_compute_network.lab[0].id
  region  = var.region
}

resource "google_compute_router_nat" "lab" {
  count                              = local.on
  name                               = "lab"
  router                             = google_compute_router.lab[0].name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}

# *.googleapis.com -> private.googleapis.com (199.36.153.8/30), so a network rule can allow Google APIs by address.
resource "google_dns_managed_zone" "googleapis" {
  count      = local.on
  name       = "googleapis"
  dns_name   = "googleapis.com."
  visibility = "private"
  private_visibility_config {
    networks { network_url = google_compute_network.lab[0].id }
  }
  depends_on = [google_project_service.api]
}

resource "google_dns_record_set" "private_vip" {
  count        = local.on
  managed_zone = google_dns_managed_zone.googleapis[0].name
  name         = "private.googleapis.com."
  type         = "A"
  ttl          = 300
  rrdatas      = ["199.36.153.8", "199.36.153.9", "199.36.153.10", "199.36.153.11"]
}

resource "google_dns_record_set" "wildcard" {
  count        = local.on
  managed_zone = google_dns_managed_zone.googleapis[0].name
  name         = "*.googleapis.com."
  type         = "CNAME"
  ttl          = 300
  rrdatas      = ["private.googleapis.com."]
}

resource "google_container_cluster" "lab" {
  count               = local.on
  name                = "lab"
  location            = var.region
  enable_autopilot    = true # Workload Identity and network policy enforcement (Dataplane V2) are on by default
  network             = google_compute_network.lab[0].id
  subnetwork          = google_compute_subnetwork.lab[0].id
  deletion_protection = false
  ip_allocation_policy {}
  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
  }
  master_authorized_networks_config {
    cidr_blocks {
      cidr_block   = var.operator_cidr
      display_name = "operator"
    }
  }
  cluster_autoscaling {
    auto_provisioning_defaults {
      service_account = google_service_account.nodes.email
      oauth_scopes    = ["https://www.googleapis.com/auth/cloud-platform"]
    }
  }
  release_channel { channel = "REGULAR" }
  depends_on = [google_project_iam_member.nodes]
}

resource "google_storage_bucket" "trees" {
  count                       = local.on
  name                        = local.bucket
  location                    = var.region
  force_destroy               = true
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  lifecycle_rule {
    condition { age = 7 }
    action { type = "Delete" }
  }
  depends_on = [google_project_service.api]
}

# Kubernetes service accounts get bucket rights directly (Workload Identity Federation). The test pods' account gets nothing.
resource "google_storage_bucket_iam_member" "prep_write" {
  count      = local.on
  bucket     = google_storage_bucket.trees[0].name
  role       = "roles/storage.objectUser"
  member     = "${local.ksa}/prep"
  depends_on = [google_container_cluster.lab]
}

resource "google_storage_bucket_iam_member" "stage_read" {
  count      = local.on
  bucket     = google_storage_bucket.trees[0].name
  role       = "roles/storage.objectViewer"
  member     = "${local.ksa}/stage"
  depends_on = [google_container_cluster.lab]
}
