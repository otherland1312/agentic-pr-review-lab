#!/usr/bin/env python3
"""Generate the "Bug attribution" workflow.

    python3 build_bug_attribution.py   # writes bug-attribution.json

One merged fix PR of github.com/n8n-io/n8n in, one draft attribution note out (a local file). Read-only on GitHub:
unauthenticated GETs only. The attribution itself is our frozen v3 system, run by the attr-service container
(compose service; attr-service/attr_service.py). See BUG-ATTRIBUTION.md.
"""
import json
import os
import uuid
from pathlib import Path

HERE = Path(__file__).parent
WF_ID = "BugAttribution01"
GH = "https://api.github.com/repos/n8n-io/n8n"
ATTR = os.environ.get("ATTR_SERVICE_URL", "http://attr-service:8093")  # compose service, no published port
DRAFT_DIR = "/home/node/.n8n-files/bug-attribution"  # host: n8n/drafts/bug-attribution
MAX_POLLS = 90  # x 20 s = 30 min


# Node helpers: same shapes as build_agent_pr_check.py (copied, so this script does not rewrite that workflow).
def nid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"bug-attribution/{name}"))


def node(name, type_, version, pos, params, **extra):
    n = {"parameters": params, "id": nid(name), "name": name, "type": type_, "typeVersion": version, "position": pos}
    n.update(extra)
    return n


def http(name, pos, method, url, body=None, **extra):
    params = {"method": method, "url": url, "options": {"timeout": 60000}}
    if body is not None:
        params.update({"sendBody": True, "specifyBody": "json", "jsonBody": body})
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, params, **extra)


def github_get(name, pos, url, full_response=False, **extra):
    """Unauthenticated GET on the public GitHub API: no credential, so no write access is possible."""
    params = {"method": "GET", "url": url, "sendHeaders": True,
              "headerParameters": {"parameters": [{"name": "Accept", "value": "application/vnd.github+json"}]},
              "options": {"timeout": 60000}}
    if full_response:
        params["options"]["response"] = {"response": {"fullResponse": True}}
    return node(name, "n8n-nodes-base.httpRequest", 4.2, pos, params, **extra)


def if_true(name, pos, expression):
    cond = {"id": nid(name + "/cond"), "leftValue": expression, "rightValue": "",
            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}
    return node(name, "n8n-nodes-base.if", 2.2, pos, {"conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [cond], "combinator": "and"}, "options": {}})


def note(name, pos, width, height, text, color=7):
    return node(name, "n8n-nodes-base.stickyNote", 1, pos, {"content": text, "width": width, "height": height, "color": color})


def set_raw(name, pos, expression):
    return node(name, "n8n-nodes-base.set", 3.4, pos, {"mode": "raw", "jsonOutput": expression, "options": {}})


def code(name, pos, filename):
    return node(name, "n8n-nodes-base.code", 2, pos, {"language": "pythonNative", "pythonCode": (HERE / "code" / filename).read_text()})


def connect(*pairs):
    out = {}
    for src, dst, *idx in pairs:
        slots = out.setdefault(src, {}).setdefault("main", [])
        i = idx[0] if idx else 0
        while len(slots) <= i:
            slots.append([])
        slots[i].append({"node": dst, "type": "main", "index": 0})
    return out


def chain(*names):
    return list(zip(names, names[1:]))


START_BODY = """={{ JSON.stringify({ fix_pr: $('Fetch fix PR').first().json.number,
  mode: $('Fix PR in (webhook)').first().json.body.mode || 'auto',
  operator_W: $('Fix PR in (webhook)').first().json.body.operator_W ?? null }) }}"""
FINISHED = f"={{{{ ['done', 'refused', 'error'].includes($json.status) || $runIndex >= {MAX_POLLS} }}}}"
RAN = "={{ $json.status === 'done' }}"
NAMED = "={{ !!$json.answer?.origin_pr }}"
COLLECT = """={{ (() => {
  const f = $('Fetch fix PR').first().json;
  const o = $('Fetch origin PR').isExecuted ? $('Fetch origin PR').first().json : null;
  return {
    request: $('Fix PR in (webhook)').first().json.body,
    fix: { number: f.number, title: f.title, url: f.html_url, mergedAt: f.merged_at, author: f.user?.login,
           files: $('Fetch fix diff').first().json.body.map(x => ({ filename: x.filename, additions: x.additions, deletions: x.deletions })) },
    attribution: $('Find origin PR: poll').last().json,
    origin: o && o.number ? { number: o.number, title: o.title, url: o.html_url, mergedAt: o.merged_at, author: o.user?.login } : null,
    trail: { execution: $execution.id, startedAt: $now.toISO() },
  };
})() }}"""

# Layout: one title sticky above the flow; one column sticky per step. Column stickies keep their text short, so the
# text ends above the nodes (nodes at y 300; loops and "No" branches at y 440-500).
Y, NY, NH = 300, 60, 560
TITLE = ("# Bug attribution: which PR caused this bug?\n"
         "**In:** a merged fix PR of n8n-io/n8n. **Our part:** an attribution system (model runs + rule checks in code) "
         "names the PR that caused the bug, or abstains. **Out:** a local draft note. **Never:** posts or writes to GitHub.")
nodes = [
    note("Title", [-200, -180], 3280, 220, TITLE, 7),
    note("Note 1", [-200, NY], 340, NH, "## 1 Fix PR in\n`{\"fix_pr\": 25146}`\n"
         "mode: replay (stored answer, $0) | run (fresh) | auto (default: replay if stored)", 7),
    note("Note 2", [160, NY], 420, NH, "## 2 Fetch fix PR + diff\nGitHub API, read only (no credential, GET only)", 4),
    note("Note 3", [600, NY], 860, NH, "## 3 Find the origin PR (our system)\n"
         "2-3 independent model runs vote on one PR. If they do not agree, an agent searches the history. "
         "Code checks the quoted diff line and the vote rules.\n"
         "Limits: $3 per fix, stops when the weekly quota is low, one fix at a time.", 6),
    note("Note 4", [1480, NY], 440, NH, "## 4 Did it run? Did it name a PR?\n"
         "Job ran? No = refused or error: no model answer.\nOrigin PR named? No = abstained.\nThe note says which.", 3),
    note("Note 5", [1940, NY], 220, NH, "## 5 Fetch origin PR\nGitHub API, read only", 4),
    note("Note 6", [2180, NY], 440, NH, "## 6 Draft note\nFirst line: REPLAY, FRESH RUN, REFUSED or ERROR.\n"
         "Answer = model claim.\nMeasured on 33 past fixes held back from development: 24 answers, 23 right "
         "(95 % interval 80-99 %); 9 abstained.", 5),
    note("Note 7", [2640, NY], 440, NH, "## 7 Save\nLocal file only. Never posted to GitHub.", 7),
    node("Fix PR in (webhook)", "n8n-nodes-base.webhook", 2, [0, Y],
         {"httpMethod": "POST", "path": "bug-attribution", "responseMode": "onReceived", "options": {}}, webhookId=nid("webhook")),
    github_get("Fetch fix PR", [240, Y], f"={GH}/pulls/{{{{ parseInt($json.body.fix_pr, 10) }}}}"),
    github_get("Fetch fix diff", [440, Y], f"={GH}/pulls/{{{{ $json.number }}}}/files?per_page=100", full_response=True),
    http("Find origin PR: start job", [680, Y], "POST", f"{ATTR}/attribute", START_BODY),
    http("Find origin PR: poll", [900, Y], "GET", f"={ATTR}/attribute/{{{{ $('Find origin PR: start job').first().json.id }}}}"),
    if_true("Job finished?", [1120, Y], FINISHED),
    node("Wait 20 s", "n8n-nodes-base.wait", 1.1, [1120, Y + 200], {"resume": "timeInterval", "amount": 20, "unit": "seconds"},
         webhookId=nid("wait")),
    if_true("Job ran?", [1540, Y], RAN),
    if_true("Origin PR named?", [1740, Y], NAMED),
    node("Not run (refused or error)", "n8n-nodes-base.noOp", 1, [1740, Y + 200], {}),
    github_get("Fetch origin PR", [2000, Y], f"={GH}/pulls/{{{{ parseInt($json.answer.origin_pr, 10) }}}}",
               onError="continueRegularOutput"),
    node("Abstained (no origin PR)", "n8n-nodes-base.noOp", 1, [2000, Y + 140], {}),
    set_raw("Collect facts for note", [2240, Y], COLLECT),
    code("Write draft note", [2440, Y], "attribution_note.py"),
    node("Note to file", "n8n-nodes-base.convertToFile", 1.1, [2700, Y], {
        "operation": "toText", "sourceProperty": "note_md", "binaryPropertyName": "data",
        "options": {"fileName": "={{ $json.file_name }}"},
    }),
    node("Save note (local only)", "n8n-nodes-base.readWriteFile", 1, [2920, Y], {
        "operation": "write",
        "fileName": f"={DRAFT_DIR}/{{{{ $('Write draft note').first().json.file_name }}}}",
        "dataPropertyName": "data", "options": {},
    }),
]
connections = connect(
    *chain("Fix PR in (webhook)", "Fetch fix PR", "Fetch fix diff", "Find origin PR: start job", "Find origin PR: poll", "Job finished?"),
    ("Job finished?", "Job ran?", 0), ("Job finished?", "Wait 20 s", 1), ("Wait 20 s", "Find origin PR: poll"),
    ("Job ran?", "Origin PR named?", 0), ("Job ran?", "Not run (refused or error)", 1),
    ("Origin PR named?", "Fetch origin PR", 0), ("Origin PR named?", "Abstained (no origin PR)", 1),
    ("Fetch origin PR", "Collect facts for note"), ("Abstained (no origin PR)", "Collect facts for note"),
    ("Not run (refused or error)", "Collect facts for note"),
    *chain("Collect facts for note", "Write draft note", "Note to file", "Save note (local only)"))

wf = {"id": WF_ID, "name": "Bug attribution: which PR caused this bug?", "nodes": nodes, "connections": connections,
      "settings": {"executionOrder": "v1", "saveManualExecutions": True}, "pinData": {}, "active": False, "tags": []}
(HERE / "bug-attribution.json").write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
print(f"wrote bug-attribution.json: {len(nodes)} nodes")
