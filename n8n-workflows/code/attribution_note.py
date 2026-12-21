# Write draft note
# Builds the markdown note for one fix PR: what happened in this execution (REPLAY, FRESH RUN, REFUSED or ERROR), the origin
# PR or an honest abstention, the stage that decided, the evidence and the run facts. The note is a DRAFT: the workflow
# saves it as a local file and never posts it.
# Input: one item from "Collect facts for note" = {request, fix, attribution, origin, trail}. Output: {note_md, file_name, summary}.
item = _items[0]["json"]
fix = item.get("fix") or {}
job = item.get("attribution") or {}
origin = item.get("origin") or None
trail = item.get("trail") or {}
ans = job.get("answer") or {}
ev = ans.get("evidence") or {}
CUTOFF = "2026-07-01"  # the model's training cutoff is 2026-06: a fix merged before this day can be in its training data
STAGE = {
    "judge": "judge (2-3 independent model runs agree on one PR, at least one with high confidence)",
    "agent": "agent (the judge runs did not agree; a model with read-only git tools found the cause)",
    "hunt": "trigger hunt (the faulty code is old; a later change made it fail)",
}
ROLE = {"writer": "this PR wrote the faulty code (model claim)",
        "trigger": "this PR is the trigger: after it, older code failed (model claim)"}
REJECTED = {"not_ancestor": "not an earlier PR", "short_quote": "quote too short", "quote_not_found": "quote not in its diff",
            "writer_not_linked": "no shared file or name with the fix", "trigger_older_than_writer": "trigger older than the writer"}
REFUSED = [("quota gate", "The quota check stopped the run."), ("busy", "Another fix was running (one fix at a time)."),
           ("not a merge commit", "The fix is not in the local copy of the n8n history."),
           ("no stored", "No stored answer exists for this fix, and mode \"replay\" does not start a run.")]


def day(ts):
    return str(ts or "")[:10]


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


status = job.get("status") or "no answer"
nfiles = len(fix.get("files") or [])
cost = float(job.get("cost_usd") or 0)
origin_pr = ans.get("origin_pr") if status == "done" else None
error = str(job.get("error") or "")
if status == "done" and job.get("kind") == "replay":
    kind = "replay"
    first = "**REPLAY – stored answer, no model call in this execution.**"
    if job.get("stored_set"):
        first += (f" The answer comes from an earlier run of the frozen attribution system (version 3) on set {job['stored_set']}"
                  + (f", finished {job['stored_date']}." if job.get("stored_date") else "."))
elif status == "done":
    kind = "run"
    first = f"**FRESH RUN** – the frozen attribution system (version 3) ran in this execution (model calls, ${cost:.2f})."
elif status == "refused":
    kind = "refused"
    why = next((text for key, text in REFUSED if key in error), "The service did not start the run.")
    first = f"**REFUSED – no model call.** {why} No answer about this fix."
else:
    kind = "error"
    first = ("**ERROR – the run did not finish in 30 min.**" if status in ("running", "queued")
             else "**ERROR – the run stopped with an error.**") + " No answer about this fix."
merged = day(fix.get("mergedAt"))
lines = [
    first,
    "",
    "> **Draft only.** Made by the n8n workflow \"Bug attribution\". It is not posted to GitHub.",
    "",
    f"## Bug attribution: fix #{fix.get('number')} {fix.get('title', '')}",
    "",
    f"Fix: {fix.get('url', '')}" + (f" · merged {merged}" if merged else "") + f" · {nfiles} file{'' if nfiles == 1 else 's'} changed",
    "",
]
if status == "done":
    known = job.get("known_in") or []
    reasons = []
    if "holdout" in known:
        reasons.append("this fix is one of the 33 holdout fixes, so this run repeats a scored case")
    if "dev" in known:
        reasons.append("this fix is in the dev set that was used to build the system (in-sample; the holdout numbers do not apply)")
    if merged and merged < CUTOFF:
        reasons.append("the fix was merged before the model's training cutoff (2026-06), so the model may know it")
    lines += ["### Answer", "", "> Answer below = model claim.",
              "> Measured before (33 held-back past fixes): 23 of 24 answers right (95 % interval 80-99 %); abstained on 9.", ""]
    if reasons:
        lines += [f"**Known case:** {'; '.join(reasons)}. This run is a repeat, not a new prediction.", ""]
if origin_pr:
    o = origin or {}
    omerged = day(o.get("mergedAt"))
    lines += [
        f"- **Origin PR: #{origin_pr}** {o.get('title', '(title not fetched)')}",
        f"  {o.get('url', 'https://github.com/n8n-io/n8n/pull/' + str(origin_pr))}" + (f" · merged {omerged}" if omerged else ""),
        f"- **Stage that decided:** {STAGE.get(ans.get('stage'), ans.get('stage'))}",
    ]
    if ans.get("confidence"):
        lines.append(f"- **Confidence:** {ans['confidence']}")
    if ev.get("role") in ROLE:
        lines.append(f"- **Role:** {ROLE[ev['role']]}")
    if ev.get("replaced_writer"):
        lines.append(f"- The judge first named #{ev['replaced_writer']} as the writer of the faulty code.")
    if ev.get("hunt_skipped"):
        lines.append(f"- Note: {ev['hunt_skipped']}.")
    lines += ["", "### Evidence (model claim, checked by code)", ""]
    if ev.get("quote"):
        lines += ["Line from the origin PR's diff (code checks that this line is in that diff):", "", "```",
                  str(ev.get("quote"))[:400], "```", ""]
    if ev.get("reason"):
        lines += [f"Reason given by the judge (model claim): {ev['reason']}", ""]
elif status == "done":
    lines += [
        "- **Abstained.** The system names no origin PR for this fix.",
        "- This is not a statement that no origin PR exists. Many fixes have no single causing PR"
        " (for example an external API change).",
    ]
    if ev.get("reason"):
        lines.append(f"- Why: {ev['reason']}")
    lines.append("")
runs = (ev.get("judge_runs") or []) if status == "done" else []


def run_origin(r):
    if r.get("origin"):
        return "#" + str(r["origin"])
    if r.get("claimed"):
        why = ", ".join(REJECTED.get(x, x) for x in (r.get("rejected") or []))
        return f"none (claimed #{r['claimed']}; rejected by code check" + (f": {why})" if why else ")")
    return "none"


if runs:
    if not origin_pr:
        lines += ["Judge runs (not accepted: the rule needs 2 runs on one PR, and one of them at high confidence):", ""]
    lines += ["| Judge run | Origin PR | Confidence | Accepted |", "| --- | --- | --- | --- |"]
    lines += [f"| {r.get('run')} | {cell(run_origin(r))} | {cell(r.get('confidence') or '-')} | {'yes' if r.get('accepted') else 'no'} |"
              for r in runs]
    lines.append("")
lines += ["### Run facts", ""]
if kind == "run":
    lines += [f"- Cost: ${cost:.2f}, list-price equivalent on the Claude subscription. The cap of "
              f"${float(job.get('cap_usd') or 3):.2f} per fix is checked before each stage; a running stage is not stopped.",
              "- Same stages and rules as the holdout run; the input text and tool versions can differ."]
else:
    lines.append(f"- Cost: ${cost:.2f} (no model call in this execution)." if kind != "error" else f"- Cost so far: ${cost:.2f}.")
if kind in ("refused", "error") and error:
    lines.append(f"- Detail: {error}")
ids = [f"job {job['id']}"] if job.get("id") else []
if trail.get("execution"):
    ids.append(f"n8n execution {trail['execution']}")
if trail.get("startedAt"):
    ids.append(f"started {trail['startedAt']}")
if ids:
    lines.append("- " + " · ".join(ids))
stamp = "".join(ch for ch in str(trail.get("startedAt", "")) if ch.isdigit())[:14] or "run"
summary = {"mode": kind, "originFound": bool(origin_pr), "originPr": origin_pr, "stage": ans.get("stage") if origin_pr else None,
           "status": status, "costUsd": job.get("cost_usd")}
return [{"json": {"note_md": "\n".join(lines) + "\n", "file_name": f"fix-{fix.get('number')}-{kind}-{stamp}-e{trail.get('execution', 0)}.md", "summary": summary}}]
