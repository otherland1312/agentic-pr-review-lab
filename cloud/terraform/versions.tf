terraform {
  required_version = ">= 1.9"
  required_providers {
    google = { source = "hashicorp/google", version = ">= 6.0, < 8.0" }
  }
}

provider "google" {
  project               = var.project
  region                = var.region
  billing_project       = var.project # the budget API needs a quota project with a user login
  user_project_override = true
}
