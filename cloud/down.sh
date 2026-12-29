#!/bin/bash
# Remove everything that costs money while it exists: cluster, NAT, DNS zone, bucket with the trees.
# Keeps the results dataset, the image registry and the budget alert (cents per month).
#   cloud/down.sh          remove the cluster parts
#   cloud/down.sh --all    remove everything, results included
set -eu
D=$(cd "$(dirname "$0")" && pwd); cd "$D/terraform"
if [ "${1:-}" = "--all" ]; then terraform destroy -input=false -auto-approve
else terraform apply -input=false -auto-approve -var cluster_enabled=false; fi
echo "left in the project:"; terraform state list
