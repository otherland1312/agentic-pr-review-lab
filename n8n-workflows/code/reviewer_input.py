# Reviewer input
# Builds the one request for the impact reviewer: the PR, the diff with new-file line numbers, and the CI results.
# Input: one item {request, pr, files, ci_selection, ci, trail} from "Run CI jobs".
# Output: the same item plus review_request = {system, prompt, model, effort} for the claude-bridge.
item = _items[0]["json"]
pr = item.get("pr") or {}
files = item.get("files") or []
ci = item.get("ci") or {}
sel = item.get("ci_selection") or {}
MAX_DIFF = 60000
MAX_LOG = 2500

SYSTEM = "\n".join([
    "You review a pull request to the n8n monorepo (workflow automation platform: nodes, editor UI, backend,",
    "public API, self-hosted and cloud, many existing installs). You get the PR text, the diff with new-file line",
    "numbers, and the results of CI jobs that were run on the PR head commit.",
    "",
    "Name the most important risks that this change brings to users, data or integrations. Check the PR's",
    "assumptions against its environment:",
    "1. Existing data: stored workflows, credentials, settings, DB rows from older versions.",
    "2. Other users of what changed: callers of changed functions, APIs or events; frontend vs backend; other nodes.",
    "3. Roles, permissions, licences: who loses access, who gets access that should not?",
    "4. External services and platforms: third-party APIs, OAuth scopes, protocols, proxies, queue mode, multi-main.",
    "5. Upgrades and defaults: what changes for an existing install after an upgrade?",
    "6. Real workflows: multi-item data, expressions, partial executions, pinned data, sub-workflows.",
    "7. Code errors in the changed lines that tests do not cover.",
    "",
    "CI results are measured facts. If a job failed, say what in the diff most likely caused it (file:line), or say",
    "that the failure is not related to the diff. A passed job proves only what that job checks.",
    "",
    "Rules: report only concrete risks with a realistic trigger and a wrong outcome. Give at most 3, most important",
    "first. Each risk must point to a changed line as file:line (use the line numbers shown in the diff).",
    "An empty list is a normal answer. Do not invent context that the diff does not show.",
    "",
    "Return ONLY JSON:",
    '{"ci_reading": "one or two sentences on what the CI results show",',
    ' "risks": [{"file": "path", "line": 123, "title": "short name of the risk", "assumption": "the assumption that is wrong",',
    '   "trigger": "realistic situation", "wrong_outcome": "what breaks for whom", "severity": "major|minor",',
    '   "confidence": "high|medium|low"}]}',
    '"major" = existing users, data or integrations break in a realistic situation; "minor" = cosmetic or unlikely.',
])


def numbered_patch(patch):
    # Prefixes each diff line with its line number in the new file (removed lines get no number).
    out, new_line = [], 0
    for line in patch.split("\n"):
        if line.startswith("@@"):
            plus = line.split("+", 1)[1] if "+" in line else "0"
            start = plus.split(" ", 1)[0].split(",", 1)[0]
            new_line = int(start) if start.isdigit() else 0
            out.append(line)
        elif line.startswith("-") or line.startswith("\\"):
            out.append("      " + line)
        else:
            out.append(str(new_line).rjust(5) + " " + line)
            new_line += 1
    return "\n".join(out)


parts = []
for f in files:
    head = f"--- {f.get('filename')} ({f.get('status', 'modified')}, +{f.get('additions', 0)} -{f.get('deletions', 0)})"
    patch = f.get("patch")
    parts.append(head + "\n" + (numbered_patch(patch) if patch else "(no patch from GitHub: binary or too large)"))
diff = "\n\n".join(parts)
truncated = len(diff) > MAX_DIFF
if truncated:
    diff = diff[:MAX_DIFF] + "\n... (diff truncated)"


def outcome(r):
    # A job killed by the watchdog (exit 137 + marker) or by the executor (no exit code) timed out. That is not a test failure.
    status = r.get("status")
    if status == "passed":
        return "passed"
    if status == "running":
        return "not finished"
    tail = str(r.get("logTail") or "")
    if r.get("exitCode") is None or (r.get("exitCode") == 137 and "::watchdog::" in tail):
        return "timed out"
    # The CI plan comes from today's workflow files. If the job's own CI script does not exist in this (older)
    # checkout, the job does not apply to this commit. That is not a failure of the PR.
    if (r.get("durationMs") or 0) < 60000 and ("Cannot find module '/w/.github/" in tail
                                               or "/w/.github/" in tail and "No such file or directory" in tail):
        return "not applicable"
    return "failed"


results = [{**r, "outcome": outcome(r)} for r in ci.get("results") or []]
started = set(r.get("key") for r in results)
not_reached = [e.get("name") for e in sel.get("selected") or [] if e.get("key") not in started]


def last_line(r):
    lines = [x.strip() for x in str(r.get("logTail") or "").split("\n") if x.strip()]
    return lines[-1] if lines else ""


# Setup failure: every job that ran failed in under 60 s, all with the same last log line. Then the jobs never
# reached the PR's code, and the cause is the environment (toolchain, registry, cache), unless the PR changes
# dependency files: then the PR is a likely cause.
DEP_FILES = ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", ".npmrc")
setup_failure = None
real = [r for r in results if r["outcome"] != "not applicable"]
if real and all(r["outcome"] == "failed" and (r.get("durationMs") or 0) < 60000 for r in real):
    ends = set(last_line(r) for r in real)
    if len(ends) == 1:
        changed = [f.get("filename", "") for f in files]
        deps = any(c.split("/")[-1] in DEP_FILES or c.startswith("patches/") for c in changed)
        setup_failure = {"kind": "dependencies" if deps else "environment", "line": ends.pop()[:300]}
pin_missing = any("::toolchain:: node pin not found" in str(r.get("logTail") or "") for r in results)
ci = {**ci, "results": results, "notReached": not_reached, "setupFailure": setup_failure, "nodePinMissing": pin_missing}


def ci_text():
    lines = [f"CI plan: {sel.get('plannedTotal', 0)} jobs in n8n's CI for this PR; "
             f"{len(sel.get('selected') or [])} selected to run here; {len(sel.get('skipped') or [])} skipped by the cap or platform; "
             f"{len(sel.get('notLocal') or [])} not run here (no local commands, e2e or GitHub API)."]
    status = ci.get("status", "not run")
    lines.append(f"Local run status: {status}" + (f" ({ci.get('error')})" if ci.get("error") else ""))
    for r in results:
        secs = (r.get("durationMs") or 0) / 1000
        label = {"timed out": "timed out (not a test failure)",
                 "not applicable": "not applicable (its CI script does not exist at this commit)"}.get(r["outcome"], r["outcome"])
        lines.append(f"- {r.get('name')}: {label} ({secs:.0f} s)")
        if r["outcome"] == "failed" and r.get("logTail"):
            lines.append("  log tail:\n" + "\n".join("    " + x for x in str(r.get("logTail"))[-MAX_LOG:].split("\n")))
    if setup_failure and setup_failure["kind"] == "environment":
        lines.append("All jobs failed in under 60 s at the same point and the PR changes no dependency files: "
                     "this is an environment failure, not evidence about the PR.")
    if setup_failure and setup_failure["kind"] == "dependencies":
        lines.append("All jobs failed in under 60 s at the same point, and the PR changes dependency files.")
    if pin_missing:
        lines.append("The checkout pins no Node version that the runner found; install or build ran on the image's Node.")
    if not_reached:
        lines.append("Selected but not reached (run unfinished or stopped): " + ", ".join(not_reached))
    return "\n".join(lines)


author = pr.get("author") or {}
prompt = "\n".join([
    f"PR #{pr.get('number')}: {pr.get('title')}",
    f"Author: {author.get('login')} ({author.get('type')}); labels: {', '.join(pr.get('labels') or []) or 'none'}",
    f"Files: {len(files)} of {pr.get('changedFiles') or len(files)}; +{pr.get('additions', 0)} -{pr.get('deletions', 0)}",
    "",
    "PR description:",
    (pr.get("body") or "(empty)")[:4000],
    "",
    "CI results (measured on the head commit):",
    ci_text(),
    "",
    "Diff (new-file line numbers on the left):",
    diff,
])

out = dict(item)
out["ci"] = ci
out["review_request"] = {"system": SYSTEM, "prompt": prompt, "model": "claude-opus-5-5", "effort": "medium"}
out["review_input"] = {"promptChars": len(prompt), "diffTruncated": truncated}
return [{"json": out}]
