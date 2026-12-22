#!/usr/bin/env python3
"""Generate "Agent PR check (MAS)" (agent-pr-check-mas.json): a copy of "Agent PR check" (v1 stays as it is) where our
multi-agent reviewer (mas-service; default reviewer v4 = l3.1, option v1 = l1) replaces the single-call "Impact reviewer".
Reviewer v4 writes and runs a test for each idea itself, so there is no separate reproduction step. It uses the same CI sub-workflow ("Agent PR check: run CI jobs").

    python3 build_agent_pr_check_mas.py   # writes agent-pr-check-mas.json (and, by the import, the v1 files unchanged)

See AGENT-PR-CHECK-MAS.md.
"""
import json
import uuid
from pathlib import Path

import build_agent_pr_check as V1   # helpers; the import regenerates the v1 JSON files (deterministic, same content)

HERE = Path(__file__).parent
MAS_ID = "AgentPrCheckMas1"
MAS = "http://mas-relay:8093"
EVIDENCE_MARK = 'lines += ["### Model claims'
MAS_POLLS = 420   # x 60 s: 7 h for prep + run (run.py wall limit 4 h)
DONE = "['done', 'dry-done', 'skipped', 'failed', 'refused', 'stopped']"


def nid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"agent-pr-check-mas/{name}"))


def node(name, type_, version, pos, params, **extra):
    n = V1.node(name, type_, version, pos, params, **extra)
    n["id"] = nid(name)
    return n


def code_src(name, pos, source):
    return node(name, "n8n-nodes-base.code", 2, pos, {"language": "pythonNative", "pythonCode": source})


def evidence_source():
    v1 = (HERE / "code" / "evidence_comment.py").read_text()
    assert v1.count(EVIDENCE_MARK) == 1, "evidence_comment.py changed: the model-claims mark is not found"
    tail = (HERE / "code" / "evidence_mas_tail.py").read_text()
    return v1[:v1.index(EVIDENCE_MARK)] + tail


def mas_http(name, pos, method, path, body=None, timeout=30000):
    """mas-service call. fullResponse + neverError: a refusal (409/429) is data for the draft, not a failed execution."""
    params = {"method": method, "url": f"={MAS}{path}" if "{{" in path else f"{MAS}{path}",
              "options": {"timeout": timeout, "response": {"response": {"fullResponse": True, "neverError": True}}}}
    if body is not None:
        params.update({"sendBody": True, "specifyBody": "json", "jsonBody": body})
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, params, retryOnFail=True, maxTries=3, waitBetweenTries=5000,
                onError="continueRegularOutput")


def wait(name, pos, seconds=60):
    return node(name, "n8n-nodes-base.wait", 1.1, pos, {"resume": "timeInterval", "amount": seconds, "unit": "seconds"},
                webhookId=nid(name + "/wait"))


def if_true(name, pos, expression):
    n = V1.if_true(name, pos, expression)
    n["id"] = nid(name)
    n["parameters"]["conditions"]["conditions"][0]["id"] = nid(name + "/cond")
    return n


PR_AND_PLAN = V1.PR_AND_PLAN.replace(
    "onlyJobs: b.onlyJobs }",
    "onlyJobs: b.onlyJobs, operatorW: (typeof b.operatorW === 'number' ? b.operatorW : null), "
    "reviewer: (typeof b.reviewer === 'string' ? b.reviewer : 'l3.1'), "
    "ticket: (b.ticket === 'auto' ? 'auto' : null), ticketText: (typeof b.ticketText === 'string' ? b.ticketText : null) }")
assert PR_AND_PLAN != V1.PR_AND_PLAN

# Node names (plain words; WORKFLOW-WORDING-REVIEW.md part B)
N_PLAN, N_JOIN, N_PICK, N_CIF = "Plan CI jobs (from n8n's workflow files)", "Join PR and plan", "Pick CI jobs (max 6, 40 min)", "Summarise CI results"
N_RS, N_RQ, N_RW, N_RP, N_RF, N_RR = ("Multi-agent review: start", "Review started?", "Wait 60 s", "Multi-agent review: poll",
                                      "Review finished?", "Review result")
N_EV, N_ANS = "Evidence comment (draft)", "Review answered?"

REQ = f"$('{N_CIF}').first().json.request"
MAS_START_BODY = (f"={{{{ JSON.stringify({{ pr: {REQ}.pr, reviewer: {REQ}.reviewer || 'l3.1', "
                  f"operatorW: {REQ}.operatorW, ticket: {REQ}.ticket, ticketText: {REQ}.ticketText }}) }}}}")   # reviewer: "l3.1" = v4 (default) or "l1" = v1; the service checks it
MAS_ID_EXPR = f"$('{N_RS}').first().json.body.id"
MAS_FINISHED = f"={{{{ {DONE}.includes($json.body?.status) || $runIndex >= {MAS_POLLS} }}}}"
MAS_RESULT = """={{ (() => {
  const base = $('%(cif)s').first().json;
  const start = $('%(rs)s').first().json;
  let mas;
  if ($('%(rp)s').isExecuted) {
    const b = $('%(rp)s').last().json.body || {};
    mas = { ...b, unfinished: !%(done)s.includes(b.status) };
    if (mas.unfinished) mas.status = 'unfinished (' + (b.status || 'no answer') + ')';
  } else {
    mas = { status: 'not started', error: (start.body && start.body.error) || (start.error && (start.error.message || JSON.stringify(start.error))) || ('HTTP ' + start.statusCode) };
  }
  return { ...base, review_request: undefined, mas };
})() }}""" % {"cif": N_CIF, "rs": N_RS, "rp": N_RP, "done": DONE}
Y, YL = 300, 160   # main row; wait + poll of each loop one row higher
NOTE_Y, NOTE_H = 40, 700
nodes = [
    V1.note("Title", [-80, -260], 4160, 260, "## Agent PR check: multi-agent review\n**In:** one n8n PR. **Our part:** run n8n's CI "
            "jobs locally, then a multi-agent review that tests its own findings. **Out:** a local draft comment that keeps "
            "measured facts and model claims apart. **Never:** posts or writes to GitHub.", 7),
    V1.note("Note 1", [-80, NOTE_Y], 220, NOTE_H, "## 1 PR in\n`{\"pr\": 40218}`\nOnly open PRs or PRs merged on/after 2026-10-04 "
            "(newer than all our evaluation data).\nOptional ticket context: `\"ticket\": \"auto\"` (public GitHub issue "
            "the PR closes) or `\"ticketText\"` (pasted ticket text).\nOptions: see AGENT-PR-CHECK-MAS.md", 7),
    V1.note("Note 2", [160, NOTE_Y], 420, NOTE_H, "## 2 Fetch PR + diff\nGitHub API, read only (no credential, GET only)", 4),
    V1.note("Note 3", [600, NOTE_Y], 640, NOTE_H, "## 3 CI plan\nCode (no LLM) reads n8n's GitHub workflow files: which jobs would "
            "run. Then a cap. Every job that does not run is listed with its reason.", 6),
    V1.note("Note 4", [1260, NOTE_Y], 420, NOTE_H, "## 4 Run CI jobs\nThrowaway containers on a real checkout of the PR head "
            "(sub-workflow). Then code summarises the results.", 5),
    V1.note("Note 5", [1700, NOTE_Y], 1200, NOTE_H, "## 5 Multi-agent review (ours, reviewer v4)\nAgents work in a real checkout. "
            "They write bug ideas, then one test for each idea. Our harness runs each test on the PR and on its base. A finding "
            "is test-backed if its test fails on the PR and passes on the base. The draft shows at most 3 alerts, test-backed "
            "first.\nLimits: max $14 per PR, weekly quota check, one PR at a time.\nOption `reviewer: \"v1\"`: our first "
            "reviewer (no tests, max $40).", 3),
    V1.note("Note 6", [2920, NOTE_Y], 640, NOTE_H, "## 6 Draft comment + save\nSummary, CI measured, review findings (measured vs "
            "model claim), not checked, trail. Local file only. Never posted to GitHub.", 4),
    V1.note("Note 7", [3580, NOTE_Y], 500, NOTE_H, "## 7 Result\nGreen nodes = the workflow ran. The CI result is the branch taken "
            "at \"CI clean?\"; the review result is the branch taken at \"Review answered?\".", 2),
    node("PR in", "n8n-nodes-base.webhook", 2, [0, Y],
         {"httpMethod": "POST", "path": "agent-pr-check-mas", "responseMode": "onReceived", "options": {}}, webhookId=nid("webhook")),
    V1.github_get("Fetch PR", [240, Y], f"={V1.GH}/pulls/{{{{ parseInt($json.body.pr, 10) }}}}"),
    V1.github_get("Fetch diff", [440, Y], f"={V1.GH}/pulls/{{{{ $json.number }}}}/files?per_page=100", full_response=True),
    V1.http(N_PLAN, [680, Y], "POST", "http://process-model:8090/pr/plan", V1.PLAN_BODY),
    V1.set_raw(N_JOIN, [880, Y], PR_AND_PLAN),
    V1.code(N_PICK, [1080, Y], "pick_ci_jobs.py"),
    node("Run CI jobs", "n8n-nodes-base.executeWorkflow", 1.2, [1340, Y], {
        "workflowId": {"__rl": True, "mode": "list", "value": V1.SUB_ID, "cachedResultName": "Agent PR check: run CI jobs"},
        "workflowInputs": {"mappingMode": "defineBelow", "value": {}, "matchingColumns": [], "schema": [],
                           "attemptToConvertTypes": False, "convertFieldsToString": True},
        "options": {},
    }),
    V1.code(N_CIF, [1540, Y], "reviewer_input.py"),
    mas_http(N_RS, [1780, Y], "POST", "/review", MAS_START_BODY),
    if_true(N_RQ, [1980, Y], "={{ $json.statusCode === 202 && !!$json.body?.id }}"),
    wait(N_RW, [2180, YL]),
    mas_http(N_RP, [2380, YL], "GET", f"/review/{{{{ {MAS_ID_EXPR} }}}}"),
    if_true(N_RF, [2580, Y], MAS_FINISHED),
    V1.set_raw(N_RR, [2780, Y], MAS_RESULT),
    code_src(N_EV, [3000, Y], evidence_source()),
    node("Draft as file", "n8n-nodes-base.convertToFile", 1.1, [3200, Y], {
        "operation": "toText", "sourceProperty": "comment_md", "binaryPropertyName": "data",
        "options": {"fileName": "={{ $json.file_name }}"},
    }),
    node("Store draft", "n8n-nodes-base.readWriteFile", 1, [3400, Y], {
        "operation": "write",
        "fileName": f"={V1.DRAFT_DIR}/{{{{ $('{N_EV}').first().json.file_name }}}}",
        "dataPropertyName": "data",
        "options": {},
    }),
]
for n in nodes:   # V1 helpers make ids in the v1 namespace; use our own ids (and webhook ids) in this workflow
    n["id"] = nid(n["name"])
SUMMARY = f"$('{N_EV}').first().json.summary"
nodes += [
    if_true("CI clean?", [3660, 220], f"={{{{ {SUMMARY}.ciClean === true }}}}"),
    node("Result: selected CI jobs passed", "n8n-nodes-base.noOp", 1, [3880, 140], {}),
    node("Result: CI failed, partial or env error", "n8n-nodes-base.noOp", 1, [3880, 300], {}),
    if_true(N_ANS, [3660, 520], f"={{{{ {SUMMARY}.masAnswered === true }}}}"),
    node("Result: review answered", "n8n-nodes-base.noOp", 1, [3880, 440], {}),
    node("Result: no review answer", "n8n-nodes-base.noOp", 1, [3880, 600], {}),
]
connections = V1.connect(
    *V1.chain("PR in", "Fetch PR", "Fetch diff", N_PLAN, N_JOIN, N_PICK, "Run CI jobs", N_CIF, N_RS, N_RQ),
    (N_RQ, N_RW, 0), (N_RQ, N_RR, 1), (N_RW, N_RP), (N_RP, N_RF), (N_RF, N_RR, 0), (N_RF, N_RW, 1),
    *V1.chain(N_RR, N_EV, "Draft as file", "Store draft"),
    ("Store draft", "CI clean?"), ("Store draft", N_ANS),
    ("CI clean?", "Result: selected CI jobs passed", 0), ("CI clean?", "Result: CI failed, partial or env error", 1),
    (N_ANS, "Result: review answered", 0), (N_ANS, "Result: no review answer", 1))

wf = {
    "id": MAS_ID,
    "name": "Agent PR check: multi-agent review",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1", "saveManualExecutions": True},
    "pinData": {},
    "active": False,
    "tags": [],
}
names = [n["name"] for n in nodes]
assert len(names) == len(set(names)) and len({n["id"] for n in nodes}) == len(nodes)
assert all(src in names and all(c["node"] in names for slot in v["main"] for c in slot) for src, v in connections.items())
(HERE / "agent-pr-check-mas.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
print(f"wrote agent-pr-check-mas.json: {len(nodes)} nodes")
