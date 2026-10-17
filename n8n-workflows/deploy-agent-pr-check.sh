#!/usr/bin/env bash
# Deploy only the "Agent PR check" workflows to the local n8n. The other workflows stay as they are.
# Tests the Code nodes, regenerates the JSON, imports and publishes both workflows, then recreates
# the n8n container (loads the drafts mount and the new published versions). Other containers are not touched.
#   ./deploy-agent-pr-check.sh
set -euo pipefail
cd "$(dirname "$0")"

(cd code && python3 -m unittest -q test_agent_pr_check)
python3 build_agent_pr_check.py
mkdir -p drafts/agent-pr-check

cli() { docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5690 n8n n8n "$@" 2>&1 | grep -E "Success|Publishing|rror" || true; }
cli import:workflow --input=/pilot/agent-pr-check-run-ci.json
cli import:workflow --input=/pilot/agent-pr-check.json
# Importing unpublishes; n8n 2.x only runs a sub-workflow that is published itself.
cli publish:workflow --id=AgentPrCheckCi01
cli publish:workflow --id=AgentPrCheck0001
docker compose up -d --no-deps --force-recreate n8n
