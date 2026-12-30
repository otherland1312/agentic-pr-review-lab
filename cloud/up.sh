#!/bin/bash
# Build the cluster and push the runner image. Costs money from here until down.sh.
#   cloud/up.sh            (needs terraform/terraform.tfvars, gcloud login, docker). YES=1 skips the question of Terraform.
set -eu
D=$(cd "$(dirname "$0")" && pwd); cd "$D/terraform"
terraform init -input=false >/dev/null
terraform apply -input=false ${YES:+-auto-approve} -var cluster_enabled=true
IMG=$(terraform output -raw runner_image); REGION=$(terraform output -raw region); PROJECT=$(terraform output -raw project)
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker build -t "$IMG" "$D/image" && docker push "$IMG"
gcloud container clusters get-credentials lab --region "$REGION" --project "$PROJECT"
echo "Cluster is up and costs money until you run cloud/down.sh"
