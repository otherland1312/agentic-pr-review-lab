#!/bin/bash
# Remove everything that costs money while it exists: cluster, NAT, DNS zone, bucket with the trees.
# Keeps the results dataset, the image registry and the budget alert (cents per month).
#   cloud/down.sh          remove the cluster parts
#   cloud/down.sh --all    remove everything, results included
set -eu
D=$(cd "$(dirname "$0")" && pwd); cd "$D/terraform"
if [ "${1:-}" = "--all" ]; then terraform destroy -input=false -auto-approve
else terraform apply -input=false -auto-approve -var cluster_enabled=false; fi
# Deleting a cluster does not delete the disks of its volumes (names pvc-...). Without a cluster they are all left over.
P=$(terraform output -raw project)
if [ -z "$(gcloud container clusters list --project "$P" --format='value(name)')" ]; then
  gcloud compute disks list --project "$P" --filter='name~^pvc-' --format='value(name,zone.basename())' |
    while read -r n z; do echo "delete left-over disk $n"; gcloud compute disks delete "$n" --zone "$z" --project "$P" --quiet; done
fi
echo "left in the project:"; terraform state list; gcloud compute disks list --project "$P" --format='value(name)'
