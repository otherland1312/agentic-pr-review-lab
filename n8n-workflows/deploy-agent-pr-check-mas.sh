#!/usr/bin/env bash
# Deploy only "Agent PR check (MAS)" to the local n8n. "Agent PR check" (v1) and its CI sub-workflow stay as they are.
# Tests the Code nodes and mas-service (stub), regenerates the JSON, imports and publishes the MAS workflow, starts the
# mas-relay container if it is not running, and restarts n8n only with --restart (n8n 2.x loads a newly published webhook at start).
#   ./deploy-agent-pr-check-mas.sh [--restart]
set -euo pipefail
cd "$(dirname "$0")"

(cd code && python3 -m unittest -q test_agent_pr_check_mas test_agent_pr_check_l3v1 test_agent_pr_check)
python3 build_agent_pr_check_mas.py
mkdir -p drafts/agent-pr-check mas-service/run

cli() { docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5690 n8n n8n "$@" 2>&1 | grep -E "Success|Publishing|rror" || true; }
cli import:workflow --input=/pilot/agent-pr-check-mas.json
cli publish:workflow --id=AgentPrCheckMas1
docker compose up -d --no-deps mas-relay
if [ "${1:-}" = "--restart" ]; then docker compose restart n8n; fi   # restart, not recreate: keeps the container config
