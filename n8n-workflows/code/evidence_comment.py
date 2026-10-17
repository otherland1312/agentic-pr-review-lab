# Evidence comment (draft)
# Builds the markdown comment. It keeps measured facts (GitHub API, CI plan, executed jobs) apart from
# model claims (impact reviewer). The comment is a DRAFT: the workflow stores it and never posts it.
# Input: one item from "Review result" = {request, pr, files, ci_selection, ci, review, review_error, review_meta, trail}.
# Output: {comment_md, file_name, summary}.
item = _items[0]["json"]
pr = item.get("pr") or {}
files = item.get("files") or []
sel = item.get("ci_selection") or {}
ci = item.get("ci") or {}
review = item.get("review") or {}
meta = item.get("review_meta") or {}
trail = item.get("trail") or {}
ICON = {"passed": "✅ passed", "failed": "❌ failed", "timed out": "⏱ timed out", "not finished": "⏳ not finished",
        "not applicable": "➖ not applicable (CI script missing at this commit)"}


def minutes(ms):
    s = round((ms or 0) / 1000)
    if s >= 60:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{(ms or 0) / 1000:.1f} s" if s < 10 else f"{s} s"


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


author = pr.get("author") or {}
head = (pr.get("headSha") or "")[:10]
lines = [
    "> **Draft only.** Made by the n8n workflow \"Agent PR check\". It is not posted to GitHub.",
    "> Measured facts and model claims are in separate sections. The reviewer is advisory only.",
    "",
    f"## Agent PR check: #{pr.get('number')} {pr.get('title', '')}",
    "",
    f"Head `{head}` · author @{author.get('login')} ({author.get('type')}) · {len(files)} files, "
    f"+{pr.get('additions', 0)} −{pr.get('deletions', 0)} · {pr.get('url', '')}",
    "",
    "### Measured and computed (no LLM)",
    "",
]

results = ci.get("results") or []
status = ci.get("status", "not run")
selected = sel.get("selected") or []
skipped_steps = {e.get("key"): e.get("skippedSteps") or 0 for e in selected}
finished = [r for r in results if (r.get("outcome") or r.get("status")) in ("passed", "failed", "timed out", "not applicable")]
not_reached = ci.get("notReached") or []
outcomes = [(r.get("outcome") or r.get("status")) for r in results]
ci_clean = bool(selected) and status == "done" and not ci.get("unfinished") and len(finished) == len(selected) and all(
    o in ("passed", "not applicable") for o in outcomes) and "passed" in outcomes
setup_failure = ci.get("setupFailure") or {}
env_failure = setup_failure.get("kind") == "environment"
if ci_clean:
    verdict = "✅ all selected jobs passed"
elif env_failure:
    verdict = ("⚠️ environment failure (not the PR): every job failed in under 60 s with the same last log line "
               f"`{cell(setup_failure.get('line'))}`. These results say nothing about the PR")
elif setup_failure.get("kind") == "dependencies":
    verdict = ("❌ setup failure: every job failed in under 60 s at the same point, and the PR changes dependency files, "
               f"so the PR is a likely cause (`{cell(setup_failure.get('line'))}`)")
else:   # say which: failed jobs, timed-out jobs, an unfinished run, or no job
    names = lambda o: ", ".join(cell(r.get("name")) for r in results if (r.get("outcome") or r.get("status")) == o)
    n_failed = sum(1 for o in outcomes if o == "failed")
    n_timeout = sum(1 for o in outcomes if o == "timed out")
    parts = []
    if n_failed:
        parts.append(f"{n_failed} of {len(selected)} jobs failed: {names('failed')}")
    if n_timeout:
        parts.append(f"{n_timeout} of {len(selected)} jobs timed out: {names('timed out')}")
    if status != "done" or ci.get("unfinished") or len(finished) < len(selected):
        parts.append(f"the run did not finish ({len(finished)} of {len(selected)} jobs finished)")
    if not selected or not results:
        parts.append("no job ran")
    if not parts:
        parts.append("no selected job passed")
    verdict = "❌ CI not clean: " + "; ".join(parts)
lines += [
    f"**CI result here: {verdict}.** {len(finished)} of {len(selected)} selected jobs finished.",
    "",
    f"**CI plan** (code, no LLM: it reads n8n's GitHub workflow files; a plan, not a measurement): {sel.get('plannedTotal', 0)} jobs. "
    f"{len(selected)} selected to run here, {len(sel.get('skipped') or [])} skipped by the cap or platform, "
    f"{len(sel.get('notLocal') or [])} not run here (no local commands, e2e or GitHub API).",
    "",
]
if results:
    lines += [f"**Jobs run here** (throwaway containers on a checkout of `{head}`; run `{ci.get('runId', '')}`, status {status}):", "",
              "| Job | Result | Time |", "| --- | --- | --- |"]
    for r in results:
        result = ICON.get(r.get("outcome") or r.get("status"), cell(r.get("outcome") or r.get("status")))
        if env_failure and (r.get("outcome") or r.get("status")) == "failed":
            result = "⚠️ failed (environment)"
        k = skipped_steps.get(r.get("key"), 0)
        if k:
            result += f" ({k} steps skipped)"
        lines.append(f"| {cell(r.get('name'))} | {result} | {minutes(r.get('durationMs'))} |")
    lines.append("")
else:
    lines += [f"**Jobs run here:** none (status: {status}{', ' + str(ci.get('error')) if ci.get('error') else ''}).", ""]
if ci.get("unfinished"):
    lines += ["⚠️ The run did not finish inside the time limit. Results above are partial.", ""]
if ci.get("nodePinMissing"):
    lines += ["⚠️ **Node pin not found** in the checkout: install or build failed on the image's Node. "
              "The failure can come from a Node version mismatch, not from the PR.", ""]
if not_reached:
    lines += ["**Selected but not reached** (run unfinished or stopped): " + ", ".join(cell(n) for n in not_reached), ""]
if any(skipped_steps.values()):
    lines += ["\"steps skipped\" = steps of the GitHub job that call external actions or only report; they did not run here.", ""]

failed = [r for r in results if (r.get("outcome") or r.get("status")) == "failed"]
for r in failed:
    tail = "\n".join(str(r.get("logTail") or "").rstrip().split("\n")[-15:])
    lines += [f"<details><summary>Log tail: {cell(r.get('name'))}</summary>", "", "```text", tail, "```", "", "</details>", ""]

not_run = (sel.get("skipped") or []) + (sel.get("notLocal") or [])
if not_run:
    lines += ["<details><summary>Not run here, with reason (" + str(len(not_run)) + ")</summary>", ""]
    for s in not_run:
        lines.append(f"- {cell(s.get('name') or s.get('key'))}: {cell(s.get('reason'))}")
    lines += ["", "</details>", ""]

def diff_lines(patch):
    # New-file line numbers that the diff shows (context and added lines), as in "Reviewer input".
    shown, new_line = set(), 0
    for line in (patch or "").split("\n"):
        if line.startswith("@@"):
            plus = line.split("+", 1)[1] if "+" in line else "0"
            start = plus.split(" ", 1)[0].split(",", 1)[0]
            new_line = int(start) if start.isdigit() else 0
        elif not (line.startswith("-") or line.startswith("\\")):
            shown.add(new_line)
            new_line += 1
    return shown


shown_lines = {f.get("filename"): diff_lines(f.get("patch")) for f in files}


def location_ok(r):
    line = r.get("line")
    if r.get("file") not in shown_lines or isinstance(line, bool) or not isinstance(line, int):
        return False
    return not shown_lines[r.get("file")] or line in shown_lines[r.get("file")]


lines += ["### Model claims (impact reviewer, not verified)", ""]
risks = review.get("risks") if isinstance(review.get("risks"), list) else []
if item.get("review_error"):
    lines += [f"The reviewer gave no usable answer: {cell(item.get('review_error'))}", ""]
else:
    if review.get("ci_reading"):
        lines += [f"**CI reading:** {review.get('ci_reading')}", ""]
    if not risks:
        lines += ["The reviewer named no risks. This does not prove that the change is safe.", ""]
    for i, r in enumerate(risks[:3], 1):
        where = f"`{r.get('file')}:{r.get('line')}`" if r.get("file") else "(no location)"
        if not location_ok(r):
            where += " ⚠️ location not in diff"
        lines += [
            f"{i}. **{r.get('title') or r.get('assumption') or 'Risk'}** at {where} ({r.get('severity', '?')}, confidence {r.get('confidence', '?')})",
            f"   - Assumption: {r.get('assumption', '')}",
            f"   - Trigger: {r.get('trigger', '')}",
            f"   - Wrong outcome: {r.get('wrong_outcome', '')}",
        ]
    if risks:
        lines.append("")

usage = meta.get("usage") or {}
tokens_in = sum(int(usage.get(k) or 0) for k in ("in", "cacheRead", "cacheWrite"))
limits = sel.get("limits") or {}
flag = any(r.get("severity") == "major" and r.get("confidence") in ("high", "medium") for r in risks)
lines += [
    "### Not checked",
    "",
] + ([f"- Only {len(files)} of {pr.get('changedFiles')} changed files were fetched (GitHub API page limit)."]
     if (pr.get("changedFiles") or 0) > len(files) else []) + [
    "- Jobs in the two lists above, including e2e tests and Docker image builds.",
    "- The checkout is the PR head commit, not GitHub's merge commit with the base branch.",
    "- Job steps that call external actions or only report (\"steps skipped\" in the table).",
    "- Cache integrity: jobs share a pnpm store and a turbo cache across runs. Code of an earlier PR could change them.",
    "- The CI plan uses n8n's current workflow files, not always the files at the PR's base commit.",
    "- The merge decision. This draft does not approve or block the PR.",
    "",
    "### Trail",
    "",
    f"- Reviewer flag (a major risk with high or medium confidence): **{'yes' if flag else 'no'}**",
    f"- Reviewer: {meta.get('model', 'n/a')} via {meta.get('via', 'n/a')}; tokens in {tokens_in}, out {usage.get('out') or 0}; "
    f"list price ${float(usage.get('listUsd') or 0):.2f}",
    f"- Limits: max {limits.get('maxJobs')} jobs, budget {limits.get('budgetMinutes')} min, "
    f"max {limits.get('jobTimeoutMinutes')} min per job",
    f"- n8n execution {trail.get('execution', 'n/a')}, started {trail.get('startedAt', 'n/a')}",
]

stamp = "".join(ch for ch in str(trail.get("startedAt", "")) if ch.isdigit())[:14] or "run"
summary = {
    "pr": pr.get("number"),
    "jobsRun": len(results),
    "jobsFailed": [r.get("name") for r in failed],
    "jobsTimedOut": [r.get("name") for r in results if r.get("outcome") == "timed out"],
    "notReached": not_reached,
    "ciClean": ci_clean,
    "envFailure": env_failure,
    "reviewerAnswered": not item.get("review_error"),
    "ciStatus": status,
    "risks": len(risks),
    "flag": flag,
}
return [{"json": {"comment_md": "\n".join(lines) + "\n", "file_name": f"pr-{pr.get('number')}-{stamp}.md", "summary": summary}}]
