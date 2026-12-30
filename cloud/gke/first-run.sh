#!/bin/bash
# The first GKE run with as few steps by hand as possible. Before it: one login, `gcloud auth login --update-adc`.
#   cloud/gke/first-run.sh check   find the billing account, make the project, write terraform.tfvars and the case file
#   cloud/gke/first-run.sh run     build, run, remove the cluster parts (costs money), then list what is left
# PROJECT=... and BILLING=... choose them by hand. The budget is 10 in the currency of the billing account.
set -euo pipefail
D=$(cd "$(dirname "$0")/.." && pwd)
TF="$D/terraform"; VARS="$TF/terraform.tfvars"; CASES="$D/results/gke-first-cases.json"
need() { command -v "$1" >/dev/null || { echo "missing: $1"; exit 2; }; }
for t in gcloud terraform kubectl docker python3; do need "$t"; done

account=$(gcloud auth list --filter=status:ACTIVE --format='value(account)' 2>/dev/null || true)
[ -n "$account" ] || { echo "Not logged in. Run: gcloud auth login --update-adc"; exit 2; }

case "${1:-}" in
check)
  if [ -z "${BILLING:-}" ]; then
    mapfile -t open < <(gcloud billing accounts list --filter=open=true --format='value(name.basename())')
    [ "${#open[@]}" -gt 0 ] || { echo "No open billing account. Add one with a payment method: https://console.cloud.google.com/billing"; exit 2; }
    [ "${#open[@]}" -eq 1 ] || { echo "More than one billing account: ${open[*]}. Choose one with BILLING=..."; exit 2; }
    BILLING=${open[0]}
  fi
  currency=$(gcloud billing accounts describe "$BILLING" --format='value(currencyCode)')
  PROJECT=${PROJECT:-$(sed -n 's/^project *= *"\(.*\)"/\1/p' "$VARS" 2>/dev/null || true)}
  PROJECT=${PROJECT:-review-lab-$(head -c 4 /dev/urandom | od -An -tx1 | tr -d ' \n')}
  gcloud projects describe "$PROJECT" >/dev/null 2>&1 || gcloud projects create "$PROJECT" --name="review lab" --quiet
  gcloud billing projects link "$PROJECT" --billing-account="$BILLING" --quiet >/dev/null
  gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com billingbudgets.googleapis.com --project "$PROJECT" --quiet
  gcloud auth application-default set-quota-project "$PROJECT" --quiet >/dev/null 2>&1 || true
  gcloud config set project "$PROJECT" --quiet >/dev/null 2>&1
  ip=$(curl -sf -m 10 https://api.ipify.org)
  cat > "$VARS" <<VARS
project         = "$PROJECT"
operator_cidr   = "$ip/32"
billing_account = "$BILLING"
budget_amount   = 10
budget_currency = "$currency"
VARS
  mkdir -p "$D/results"; python3 -I "$D/gke/make-first-case.py" "$CASES"
  terraform -chdir="$TF" init -input=false >/dev/null
  terraform -chdir="$TF" plan -input=false -var cluster_enabled=true -no-color | grep -E '^Plan:|will be created' | sed 's/^ *//'
  echo "ready: project $PROJECT, billing $BILLING ($currency), control plane only from $ip"
  ;;
run)
  [ -f "$VARS" ] && [ -f "$CASES" ] || { echo "run 'check' first"; exit 2; }
  s=$(date +%s)
  YES=1 MAX_MINUTES=${MAX_MINUTES:-120} "$D/run.sh" "$CASES" || echo "run failed: the cluster parts are removed anyway"
  echo "wall time $(( $(date +%s) - s )) s"
  P=$(sed -n 's/^project *= *"\(.*\)"/\1/p' "$VARS")
  echo "left in Terraform:"; terraform -chdir="$TF" state list
  echo "clusters:"; gcloud container clusters list --project "$P" --format='value(name)'
  echo "NAT routers:"; gcloud compute routers list --project "$P" --format='value(name)'
  ;;
*) sed -n '2,5p' "$0"; exit 2 ;;
esac
