#!/usr/bin/env python3
"""Generate the "Agent PR check" workflows (called by build_workflows.py, or run alone).

    python3 build_agent_pr_check.py   # writes agent-pr-check.json and agent-pr-check-run-ci.json

One PR of github.com/n8n-io/n8n in, one draft evidence comment out (a local file). Read-only on GitHub:
the GitHub calls are unauthenticated GETs, so the workflow has no write scope at all.
See AGENT-PR-CHECK.md.
"""
import json
import uuid
from pathlib import Path

HERE = Path(__file__).parent
MAIN_ID = "AgentPrCheck0001"
SUB_ID = "AgentPrCheckCi01"
GH = "https://api.github.com/repos/n8n-io/n8n"
DRAFT_DIR = "/home/node/.n8n-files/agent-pr-check"  # host: n8n/drafts/agent-pr-check (see docker-compose.yml)


def nid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"agent-pr-check/{name}"))


def node(name, type_, version, pos, params, **extra):
    n = {"parameters": params, "id": nid(name), "name": name, "type": type_, "typeVersion": version, "position": pos}
    n.update(extra)
    return n


def code(name, pos, filename):
    source = (HERE / "code" / filename).read_text()
    return node(name, "n8n-nodes-base.code", 2, pos, {"language": "pythonNative", "pythonCode": source})


def http(name, pos, method, url, body=None, timeout=120000, **extra):
    params = {"method": method, "url": url, "options": {"timeout": timeout}}
    if body is not None:
        params.update({"sendBody": True, "specifyBody": "json", "jsonBody": body})
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, params, **extra)


def github_get(name, pos, url, full_response=False):
    """Unauthenticated GET on the public GitHub API: no credential, so no write access is possible."""
    params = {
        "method": "GET", "url": url,
        "sendHeaders": True,
        "headerParameters": {"parameters": [{"name": "Accept", "value": "application/vnd.github+json"}]},
        "options": {"timeout": 60000},
    }
    if full_response:
        params["options"]["response"] = {"response": {"fullResponse": True}}
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, params)


def set_raw(name, pos, expression):
    return node(name, "n8n-nodes-base.set", 3.4, pos, {"mode": "raw", "jsonOutput": expression, "options": {}})


def if_true(name, pos, expression):
    cond = {"id": nid(name + "/cond"), "leftValue": expression, "rightValue": "",
            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}
    return node(name, "n8n-nodes-base.if", 2.2, pos, {"conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [cond], "combinator": "and"}, "options": {}})


def note(name, pos, width, height, text, color=7):
    return node(name, "n8n-nodes-base.stickyNote", 1, pos, {"content": text, "width": width, "height": height, "color": color})


def connect(*pairs):
    out = {}
    for p in pairs:
        src, dst = p[0], p[1]
        idx = p[2] if len(p) > 2 else 0
        slots = out.setdefault(src, {}).setdefault("main", [])
        while len(slots) <= idx:
            slots.append([])
        slots[idx].append({"node": dst, "type": "main", "index": 0})
    return out


def chain(*names):
    return list(zip(names, names[1:]))


# --------------------------------------------------------------------------- main workflow

PLAN_BODY = """={{ JSON.stringify({ pr: (p => ({
  number: p.number, title: p.title, draft: p.draft,
  headRef: p.head.ref, headSha: p.head.sha, baseRef: p.base.ref, baseSha: p.base.sha,
  fork: p.head.repo?.full_name !== 'n8n-io/n8n',
  author: { login: p.user.login, type: p.user.type },
  labels: p.labels.map(l => l.name),
  files: $json.body.map(f => ({ filename: f.filename, additions: f.additions }))
}))($('Fetch PR').first().json) }) }}"""

PR_AND_PLAN = """={{ (() => {
  const p = $('Fetch PR').first().json;
  const b = $('PR in').first().json.body || {};
  return {
    request: { pr: Number(b.pr), maxJobs: b.maxJobs, budgetMinutes: b.budgetMinutes, jobTimeoutMinutes: b.jobTimeoutMinutes, onlyJobs: b.onlyJobs },
    pr: { number: p.number, title: p.title, body: p.body || '', url: p.html_url, state: p.state, mergedAt: p.merged_at,
          draft: p.draft, headSha: p.head.sha, baseSha: p.base.sha, baseRef: p.base.ref,
          author: { login: p.user.login, type: p.user.type }, labels: p.labels.map(l => l.name),
          additions: p.additions, deletions: p.deletions, changedFiles: p.changed_files },
    files: $('Fetch diff').first().json.body.map(f => ({ filename: f.filename, status: f.status, additions: f.additions, deletions: f.deletions, patch: f.patch || null })),
    plan: $json,
    trail: { execution: $execution.id, startedAt: $now.toISO() },
  };
})() }}"""

REVIEW_RESULT = """={{ (() => {
  const base = $('Reviewer input').first().json;
  let review = null, err = null;
  if ($json.error) err = 'bridge error: ' + JSON.stringify($json.error).slice(0, 300);
  else {
    try {
      const m = String($json.output || '').match(/\\{[\\s\\S]*\\}/);
      review = m ? JSON.parse(m[0]) : null;
      if (!review) err = 'no JSON in the answer';
    } catch (e) { err = 'invalid JSON in the answer: ' + e.message; }
  }
  return { ...base, review_request: undefined, review, review_error: err,
           review_raw: String($json.output || '').slice(0, 20000),
           review_meta: { model: $json.model, via: $json.via, usage: $json.usage } };
})() }}"""

Y = 300
NOTE_Y, NOTE_H = 60, 420
main_nodes = [
    note("Note 1", [-80, NOTE_Y], 220, NOTE_H, "## 1 PR in\nPOST /webhook/agent-pr-check\n`{\"pr\": 40218}`\nOptional: maxJobs, budgetMinutes, jobTimeoutMinutes, onlyJobs", 7),
    note("Note 2", [160, NOTE_Y], 420, NOTE_H, "## 2 Fetch PR + diff\nGitHub API, read only (no credential, GET only)", 4),
    note("Note 3", [600, NOTE_Y], 640, NOTE_H, "## 3 CI plan\nCode (no LLM) reads n8n's GitHub workflow files: which jobs would run.\nThen a cap: max jobs and a time budget. "
         "Every job that does not run is listed with its reason.", 6),
    note("Note 4", [1260, NOTE_Y], 220, NOTE_H, "## 4 Run CI jobs\nThrowaway containers on a real checkout (sub-workflow)", 5),
    note("Note 5", [1500, NOTE_Y], 640, NOTE_H, "## 5 Impact reviewer\nOne Claude call: diff + CI results in, top risks with file:line out", 3),
    note("Note 6", [2160, NOTE_Y], 220, NOTE_H, "## 6 Evidence comment (draft)\nMeasured facts vs model claims", 4),
    note("Note 7", [2400, NOTE_Y], 420, NOTE_H, "## 7 Store draft\nLocal file only. Never posted to GitHub.", 7),
    note("Note 8", [2840, NOTE_Y], 460, 660, "## 8 Result\nGreen nodes = the workflow ran. The CI result is the branch taken at \"CI clean?\"; "
         "the reviewer result is the branch taken at \"Reviewer answered?\".", 2),
    node("PR in", "n8n-nodes-base.webhook", 2, [0, Y],
         {"httpMethod": "POST", "path": "agent-pr-check", "responseMode": "onReceived", "options": {}}, webhookId=nid("webhook")),
    github_get("Fetch PR", [240, Y], f"={GH}/pulls/{{{{ parseInt($json.body.pr, 10) }}}}"),
    github_get("Fetch diff", [440, Y], f"={GH}/pulls/{{{{ $json.number }}}}/files?per_page=100", full_response=True),
    http("CI plan", [680, Y], "POST", "http://process-model:8090/pr/plan", PLAN_BODY),
    set_raw("PR + plan", [880, Y], PR_AND_PLAN),
    code("Pick CI jobs (cap)", [1080, Y], "pick_ci_jobs.py"),
    node("Run CI jobs", "n8n-nodes-base.executeWorkflow", 1.2, [1340, Y], {
        "workflowId": {"__rl": True, "mode": "list", "value": SUB_ID, "cachedResultName": "Agent PR check: run CI jobs"},
        "workflowInputs": {"mappingMode": "defineBelow", "value": {}, "matchingColumns": [], "schema": [],
                           "attemptToConvertTypes": False, "convertFieldsToString": True},
        "options": {},
    }),
    code("Reviewer input", [1580, Y], "reviewer_input.py"),
    http("Impact reviewer", [1800, Y], "POST", "http://claude-bridge:8092/complete",
         "={{ JSON.stringify($json.review_request) }}", timeout=900000,
         retryOnFail=True, maxTries=2, waitBetweenTries=5000, onError="continueRegularOutput"),
    set_raw("Review result", [2020, Y], REVIEW_RESULT),
    code("Evidence comment (draft)", [2240, Y], "evidence_comment.py"),
    node("Draft as file", "n8n-nodes-base.convertToFile", 1.1, [2480, Y], {
        "operation": "toText", "sourceProperty": "comment_md", "binaryPropertyName": "data",
        "options": {"fileName": "={{ $json.file_name }}"},
    }),
    node("Store draft", "n8n-nodes-base.readWriteFile", 1, [2680, Y], {
        "operation": "write",
        "fileName": f"={DRAFT_DIR}/{{{{ $('Evidence comment (draft)').first().json.file_name }}}}",
        "dataPropertyName": "data",
        "options": {},
    }),
]
SUMMARY = "$('Evidence comment (draft)').first().json.summary"
main_nodes += [
    if_true("CI clean?", [2920, 220], f"={{{{ {SUMMARY}.ciClean === true }}}}"),
    node("Result: selected CI jobs passed", "n8n-nodes-base.noOp", 1, [3160, 140], {}),
    node("Result: CI failed, partial or env error", "n8n-nodes-base.noOp", 1, [3160, 300], {}),
    if_true("Reviewer answered?", [2920, 520], f"={{{{ {SUMMARY}.reviewerAnswered === true }}}}"),
    node("Result: reviewer answered", "n8n-nodes-base.noOp", 1, [3160, 440], {}),
    node("Result: no reviewer answer", "n8n-nodes-base.noOp", 1, [3160, 600], {}),
]
main_connections = connect(*chain(
    "PR in", "Fetch PR", "Fetch diff", "CI plan", "PR + plan", "Pick CI jobs (cap)", "Run CI jobs",
    "Reviewer input", "Impact reviewer", "Review result", "Evidence comment (draft)", "Draft as file", "Store draft"),
    ("Store draft", "CI clean?"), ("Store draft", "Reviewer answered?"),
    ("CI clean?", "Result: selected CI jobs passed", 0), ("CI clean?", "Result: CI failed, partial or env error", 1),
    ("Reviewer answered?", "Result: reviewer answered", 0), ("Reviewer answered?", "Result: no reviewer answer", 1))

main = {
    "id": MAIN_ID,
    "name": "Agent PR check",
    "nodes": main_nodes,
    "connections": main_connections,
    "settings": {"executionOrder": "v1", "saveManualExecutions": True},
    "pinData": {},
    "active": False,
    "tags": [],
}

# --------------------------------------------------------------------------- sub-workflow: run CI jobs

START_RUN_BODY = "={{ JSON.stringify({ sha: $json.ci_selection.sha, jobs: $json.ci_selection.jobs, network: 'on' }) }}"
FINISHED = "={{ ['done', 'error'].includes($json.status) || $runIndex >= $('Start').first().json.ci_selection.maxPolls }}"
CI_RESULT = """={{ (() => {
  const s = $('Start').first().json;
  if (!$('Poll run').isExecuted) return { ...s, ci: { status: 'not run', results: [] } };
  const r = $('Poll run').last().json;
  const finished = ['done', 'error'].includes(r.status);
  return { ...s, ci: {
    runId: r.id, status: r.status, error: r.error || null, unfinished: !finished, network: r.network,
    results: (r.results || []).map(x => ({ key: x.key, name: x.name, status: x.status, exitCode: x.exitCode ?? null,
      durationMs: x.durationMs ?? (Date.now() - Date.parse(x.startedAt)), logTail: (x.logTail || '').slice(-4000) })),
  } };
})() }}"""

sub_nodes = [
    node("Start", "n8n-nodes-base.executeWorkflowTrigger", 1.1, [0, 300], {"inputSource": "passthrough"}),
    if_true("Any jobs?", [220, 300], "={{ ($json.ci_selection?.jobs || []).length > 0 }}"),
    http("Start CI run", [440, 200], "POST", "http://ci-executor:8091/runs", START_RUN_BODY),
    node("Wait 30 s", "n8n-nodes-base.wait", 1.1, [660, 200], {"resume": "timeInterval", "amount": 30, "unit": "seconds"},
         webhookId=nid("wait")),
    http("Poll run", [880, 200], "GET", "=http://ci-executor:8091/runs/{{ $('Start CI run').first().json.id }}"),
    if_true("Run finished?", [1100, 200], FINISHED),
    set_raw("CI result", [1340, 300], CI_RESULT),
]
sub_connections = connect(
    ("Start", "Any jobs?"),
    ("Any jobs?", "Start CI run", 0),
    ("Any jobs?", "CI result", 1),
    ("Start CI run", "Wait 30 s"),
    ("Wait 30 s", "Poll run"),
    ("Poll run", "Run finished?"),
    ("Run finished?", "CI result", 0),
    ("Run finished?", "Wait 30 s", 1),
)
sub = {
    "id": SUB_ID,
    "name": "Agent PR check: run CI jobs",
    "nodes": sub_nodes,
    "connections": sub_connections,
    "settings": {"executionOrder": "v1", "callerPolicy": "workflowsFromSameOwner"},
    "pinData": {},
    "active": False,
    "tags": [],
}

for filename, wf in (("agent-pr-check.json", main), ("agent-pr-check-run-ci.json", sub)):
    (HERE / filename).write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {filename}: {len(wf['nodes'])} nodes")
