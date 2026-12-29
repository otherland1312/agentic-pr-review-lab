variable "project" {
  description = "Google Cloud project id. The owner makes the project and links billing."
  type        = string
}

variable "region" {
  description = "Region for the cluster, bucket, registry and dataset."
  type        = string
  default     = "europe-west3" # Frankfurt
}

variable "operator_cidr" {
  description = "The only address range that may reach the cluster control plane, for example your IP with /32."
  type        = string
}

variable "cluster_enabled" {
  description = "true: build the parts that cost money while they exist (cluster, NAT, DNS zone, bucket). down.sh sets false."
  type        = bool
  default     = false
}

variable "billing_account" {
  description = "Billing account id (XXXXXX-XXXXXX-XXXXXX) for the budget alert."
  type        = string
}

variable "budget_amount" {
  description = "Monthly budget. Alerts go to the billing admins at 50, 90 and 100 percent. An alert does not stop spending."
  type        = number
  default     = 10
}

variable "budget_currency" {
  description = "Must be the currency of the billing account."
  type        = string
  default     = "EUR"
}
