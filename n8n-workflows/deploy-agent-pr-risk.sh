#!/usr/bin/env bash
# Test, build, import and publish "Agent PR risk check", then restart the local n8n. Other workflows stay as they are.
set -euo pipefail
cd "$(dirname "$0")"

(cd code && python3 -m unittest -q test_agent_pr_risk)
python3 build_agent_pr_risk.py
mkdir -p drafts/agent-pr-risk

cli() { docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5690 n8n n8n "$@" 2>&1 | grep -E "Success|Publishing|rror" || true; }
cli import:workflow --input=/pilot/agent-pr-risk.json
cli publish:workflow --id=AgentPrRisk00001
docker compose up -d --no-deps --force-recreate n8n
