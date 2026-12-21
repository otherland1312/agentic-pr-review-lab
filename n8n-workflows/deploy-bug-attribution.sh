#!/usr/bin/env bash
# Deploy only the "Bug attribution" workflow and its attr-service. The other workflows and containers stay as they are.
# Regenerates the JSON, runs the tests ($0, no model call), builds/starts attr-service, imports and publishes the workflow, restarts n8n.
#   ./deploy-bug-attribution.sh
set -euo pipefail
cd "$(dirname "$0")"

python3 build_bug_attribution.py
(cd code && python3 -m unittest -q test_bug_attribution)
(cd attr-service && python3 -m unittest -q test_attr_service 2>/dev/null)
mkdir -p drafts/bug-attribution attr-service/jobs attr-service/results
docker compose up -d --build --no-deps attr-service

cli() { docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5690 n8n n8n "$@" 2>&1 | grep -E "Success|Publishing|rror" || true; }
cli import:workflow --input=/pilot/bug-attribution.json
cli publish:workflow --id=BugAttribution01
docker compose restart n8n
