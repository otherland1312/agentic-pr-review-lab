#!/usr/bin/env python3
"""Generate "Agent PR risk check" (agent-pr-risk.json).

    python3 build_agent_pr_risk.py

One n8n PR in, one note for the reviewer out: which code rules ask for a person, the size, and what can go wrong.
Read-only on GitHub (unauthenticated GET), the draft is a local file. See AGENT-PR-RISK.md.
"""
import json
import uuid
from pathlib import Path

import build_agent_pr_check as V1   # node helpers; the import writes the v1 JSON files again (same content)

HERE = Path(__file__).parent
DRAFT_DIR = "/home/node/.n8n-files/agent-pr-risk"
OWNERS_URL = "https://raw.githubusercontent.com/n8n-io/n8n/master/OWNERS"
nid = lambda name: str(uuid.uuid5(uuid.NAMESPACE_URL, f"agent-pr-risk/{name}"))

# n8n LICENSE.md: ".ee." in a file name or ".ee" in a folder name = enterprise licence. The patch is dropped here already.
JOIN = """={{ (() => {
  const ee = n => /\\.ee\\./.test((n || '').split('/').pop()) || (n || '').split('/').slice(0, -1).some(s => s.includes('.ee'));
  const p = $('Fetch PR').first().json;
  return {
    pr: { number: p.number, title: p.title, body: p.body || '', changedFiles: p.changed_files, headSha: p.head.sha },
    files: $('Fetch files').first().json.body.map(f => ({ filename: f.filename, previous_filename: f.previous_filename || null,
      status: f.status, additions: f.additions, deletions: f.deletions,
      patch: (ee(f.filename) || ee(f.previous_filename)) ? null : (f.patch || null) })),
    owners: $json.data || '',
  };
})() }}"""

ANSWER = """={{ (() => {
  const base = $('Code rules').first().json;
  let parsed = null;
  try { const m = String($json.output || '').match(/\\{[\\s\\S]*\\}/); parsed = m ? JSON.parse(m[0]) : null; } catch (e) {}
  const error = $json.error ? String($json.error.message || JSON.stringify($json.error)).slice(0, 300) : null;
  return { pr: base.pr, risk_rules: base.risk_rules, risk_answer: { parsed, usage: $json.usage || null, error } };
})() }}"""

Y, NY, NH = 300, 20, 460
owners = V1.http("Fetch OWNERS", [640, Y], "GET", OWNERS_URL, timeout=60000, onError="continueRegularOutput")
owners["parameters"]["options"]["response"] = {"response": {"responseFormat": "text", "outputPropertyName": "data"}}


nodes = [
    V1.note("Title", [-80, -220], 2780, 200, "## Agent PR risk check\n**In:** one n8n PR. **Out:** a note for the reviewer: which rules ask for a "
            "person, the size, and what can go wrong. **Never:** approves, merges or writes to GitHub.", 7),
    V1.note("Note 1", [-80, NY], 900, NH, "## 1 Read the PR\nTitle, description, files and n8n's own `OWNERS` file. GET only, no credential.", 4),
    V1.note("Note 2", [840, NY], 440, NH, "## 2 Code rules (no model)\nSome changes always need a person: `OWNERS` required paths, CI, "
            "migrations, login, credentials, dependencies.", 6),
    V1.note("Note 3", [1300, NY], 660, NH, "## 3 One model question\nWhat can go wrong, and what should a person look at first? "
            "It gives no risk tier: an earlier version with a tier failed our test.", 3),
    V1.note("Note 4", [1980, NY], 720, NH, "## 4 Note for the reviewer\nA local draft file and one green branch.", 2),
    V1.node("PR in", "n8n-nodes-base.webhook", 2, [0, Y],
            {"httpMethod": "POST", "path": "agent-pr-risk", "responseMode": "onReceived", "options": {}}, webhookId=nid("webhook")),
    V1.github_get("Fetch PR", [220, Y], f"={V1.GH}/pulls/{{{{ parseInt($json.body.pr, 10) }}}}"),
    V1.github_get("Fetch files", [430, Y], f"={V1.GH}/pulls/{{{{ $json.number }}}}/files?per_page=100", full_response=True),
    owners,
    V1.set_raw("Join", [880, Y], JOIN),
    V1.code("Code rules", [1100, Y], "risk_input.py"),
    V1.http("Ask the model", [1340, Y], "POST", "http://claude-bridge:8092/complete", "={{ JSON.stringify($json.risk_request) }}",
            timeout=900000, retryOnFail=True, maxTries=2, waitBetweenTries=5000, onError="continueRegularOutput"),
    V1.set_raw("Read answer", [1560, Y], ANSWER),
    V1.code("Final note", [1780, Y], "risk_result.py"),
    V1.node("Draft as file", "n8n-nodes-base.convertToFile", 1.1, [2020, Y], {
        "operation": "toText", "sourceProperty": "comment_md", "binaryPropertyName": "data", "options": {"fileName": "={{ $json.file_name }}"}}),
    V1.node("Store draft", "n8n-nodes-base.readWriteFile", 1, [2200, Y], {
        "operation": "write", "fileName": f"={DRAFT_DIR}/{{{{ $('Final note').first().json.file_name }}}}", "dataPropertyName": "data", "options": {}}),
    V1.if_true("Rule asks for a person?", [2360, Y], "={{ $('Final note').first().json.risk.person_by_rule === true }}"),
    V1.node("A rule asks for a person", "n8n-nodes-base.noOp", 1, [2560, 200], {}),
    V1.node("No rule applies", "n8n-nodes-base.noOp", 1, [2560, 400], {}),
]
for n in nodes:
    n["id"] = nid(n["name"])
connections = V1.connect(
    *V1.chain("PR in", "Fetch PR", "Fetch files", "Fetch OWNERS", "Join", "Code rules", "Ask the model", "Read answer", "Final note",
              "Draft as file", "Store draft", "Rule asks for a person?"),
    ("Rule asks for a person?", "A rule asks for a person", 0), ("Rule asks for a person?", "No rule applies", 1))
wf = {"id": "AgentPrRisk00001", "name": "Agent PR risk check", "nodes": nodes, "connections": connections,
      "settings": {"executionOrder": "v1", "saveManualExecutions": True}, "pinData": {}, "active": False, "tags": []}
(HERE / "agent-pr-risk.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
print(f"wrote agent-pr-risk.json: {len(nodes)} nodes")
