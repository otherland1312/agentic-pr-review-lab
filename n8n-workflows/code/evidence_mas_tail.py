# ---- Multi-agent review part. build_agent_pr_check_mas.py appends this to the CI part of evidence_comment.py (all lines before
# its "Model claims" section), so the CI section stays the same code as in "Agent PR check".
# Input item: the CI part fields + mas (GET /review/<id> of mas-service) + fa (GET /reproduce/<id>, or null).
# Output: {comment_md, file_name, summary}.
mas = item.get("mas") or {}
fa = item.get("fa")
mstatus = mas.get("status") or "not started"
limits = sel.get("limits") or {}
alerts = mas.get("alerts") if isinstance(mas.get("alerts"), list) else []
l3 = mas.get("reviewer") == "l3.1"   # reviewer l3.1: alerts = test-backed top alerts; untested = the rest (folded)
untested = mas.get("untested") if isinstance(mas.get("untested"), list) else []
WF_NAME = "Agent PR check: multi-agent review"
lines = [l.replace("Made by the n8n workflow \"Agent PR check\".", f"Made by the n8n workflow \"{WF_NAME}\".")
         .replace("The reviewer is advisory only.", "The multi-agent review is advisory only.")
         .replace("## Agent PR check:", "## Agent PR check (multi-agent review):")
         .replace("### Measured and computed (no LLM)", "### CI measured (no LLM)") for l in lines]
# Every stub path gets the banner: a stub review, a stub reproduction, or a stub note from mas-service --stub.
stub = (mas.get("stub") is True or (fa or {}).get("stub") is True or "STUB" in str(mas.get("note") or "")
        or "STUB" in str((fa or {}).get("note") or ""))
STATUS = {"done": "finished", "dry-done": "dry run (the service ran without paid agents)", "skipped": "skipped",
          "failed": "failed", "refused": "refused", "stopped": "stopped (quota)", "not started": "not started"}
VERDICT = {"CONFIRMED_BY_EXECUTION": "test fails on PR, passes on base", "REFUTED": "disproved",
           "UNREFUTED": "not disproved, not tested"}
ROLE = {"GEN-1": "general", "GEN-2": "general", "L-contracts": "broken contracts", "L-logic": "wrong logic", "GEN-fill": "coverage fill"}
CHECK = {"a_reproduced": "reproduced", "b_oracle_ok": "expected behaviour quoted from n8n files",
         "c_entry_point": "reached from a real entry point", "d_tier_t1_t2": "needs only a common setup"}
plain = lambda st: STATUS.get(st, st)


def first_int(x):
    s = str(x if x is not None else "").split("-")[0].strip()
    return int(s) if s.isdigit() else None


def usd(x):
    try:
        return f"${float(x):.2f}"
    except (TypeError, ValueError):
        return None


def agents(n):
    return f"{n} independent agent" + ("" if n == 1 else "s")


def tag_of(a):
    rr = a.get("rerun") or {}
    if a.get("confirmed_by_execution") is True and rr.get("kind") == "new_feature":
        return ("measured", "**Measured (new behaviour):** a test that a second agent wrote fails with an assertion on the PR; on the "
                "base it does not fail with the same assertion. Our harness ran it again 2 times, with the same result. That the "
                "test checks this finding is a model claim.")
    if a.get("confirmed_by_execution") is True:
        return ("measured", "**Measured (regression):** a test that a second agent wrote fails with an assertion on the PR and "
                "passes on the base. Our harness ran it again 2 times, with the same result. That the test checks this finding "
                "is a model claim.")
    if a.get("verdict") == "CONFIRMED_BY_EXECUTION":
        return ("model claim", "Model claim: the second agent said its test confirms it, but our harness re-run did not "
                f"reproduce it ({cell(rr.get('why') or 'no reason given')}).")
    return ("model claim", "Model claim: a second agent tried to disprove it and did not; no test was run for it.")


confirmed = alerts if l3 else [a for a in alerts if a.get("confirmed_by_execution") is True]
fa_reproduced = bool(fa) and fa.get("status") == "done" and fa.get("reproduced") is True

# ---- 3-line summary at the top (after the title and head lines)
req = item.get("request") or {}
dry_ci = bool(req.get("onlyJobs"))
ci_line = (f"DRY RUN: {len(results)} of {sel.get('plannedTotal', 0)} CI jobs ran here (onlyJobs). " if dry_ci else "") + \
    f"{verdict} ({len(finished)} of {len(selected)} selected jobs finished)"
if l3 and mstatus == "done" and (alerts or untested):
    a0, t0 = (alerts[0], "measured: test " + str(alerts[0].get("replay") or "fails on PR")) if alerts else (untested[0], "no tier-T test")
    top_line = f"{cell(str(a0.get('problem') or '')[:140])} at `{a0.get('file')}:{a0.get('line')}` ({cell(t0)})"
elif mstatus == "done" and alerts:
    a0 = alerts[0]
    t0 = tag_of(a0)[0]
    if t0 != "measured" and fa_reproduced:
        t0 = "model claim; its reproduction test fails on the PR (measured)"
    top_line = f"{cell(str(a0.get('claim') or '')[:140])} at `{a0.get('file')}:{a0.get('line')}` ({t0})"
elif mstatus == "done":
    top_line = "none (no finding passed the alert rule)"
else:
    top_line = f"no review result ({plain(mstatus)})"
costs = [f"review {usd(mas.get('usd'))}" if usd(mas.get("usd")) else None,
         f"reproduction {usd(fa.get('usd'))}" if fa and usd(fa.get("usd")) else None]
cost_line = (", ".join(c for c in costs if c) + " (subscription, CLI list price)") if any(costs) else "no paid model call"
head_i = next((i for i, l in enumerate(lines) if l.startswith("Head `")), len(lines) - 1)
lines[head_i + 1:head_i + 1] = ["", "**Summary**", f"- CI: {ci_line}", f"- Top finding: {top_line}", f"- Cost: {cost_line}"]
if stub:
    lines = ["> ⚠️ **STUB – not a real run.** The review and reproduction parts are fixed test answers of the stub service.", ""] + lines

TIER = {"T": "test fails on PR", "U": "test not fully proven", "R": "code trace, no test"}


def fence(code):
    run, best = 0, 0
    for ch in code:
        run = run + 1 if ch == "`" else 0
        best = max(best, run)
    return "`" * max(3, best + 1)


def lang(path):
    ext = str(path or "").rsplit(".", 1)[-1].lower()
    return {"ts": "ts", "tsx": "tsx", "js": "js", "mjs": "js", "cjs": "js", "vue": "vue", "sh": "bash"}.get(ext, "")


if l3:
    lines += ["### Test-backed findings (reviewer l3.1)" + (" – STUB, not a real run" if stub else ""), ""]
else:
    lines += ["### Multi-agent review: findings" + (" – STUB, not a real run" if stub else ""), ""]
if l3 and mstatus == "done":
    lines += [f"{mas.get('n_ideas', 0)} ideas from the review agents; {mas.get('n_alerts_all', len(alerts) + len(untested))} passed "
              f"the show rule. {len(alerts)} of the top 3 {'has' if len(alerts) == 1 else 'have'} a test that our harness ran on the PR and on its base (measured). "
              "An agent wrote each test; that the test checks the finding is a model claim.", ""]
    if not alerts:
        lines += ["No finding has a test that fails on the PR. This does not prove that the change is safe.", ""]
    for i, a in enumerate(alerts[:3], 1):
        where = f"`{a.get('file')}:{a.get('line')}`" if a.get("file") else "(no location)"
        if not location_ok({"file": a.get("file"), "line": first_int(a.get("line"))}):
            where += " ⚠️ location not in diff"
        lines += [f"{i}. **{cell(str(a.get('problem') or '')[:400])}** at {where}" + (f" (impact: {cell(a.get('impact'))})" if a.get("impact") else ""),
                  f"   - Test: `{cell(a.get('test_rel') or a.get('test_file') or '?')}`",
                  f"   - Result (measured, our harness): {cell(a.get('replay') or 'fails on PR')}"]
        sig = [x for x in a.get("signature") or [] if x][:2]
        if sig:
            lines.append("   - Failure: " + "; ".join(f"`{cell(x)[:160]}`" for x in sig))
        code = a.get("test_code")
        if code:
            f = fence(code)
            more = f" (first 40 of {a.get('test_lines')} lines)" if (a.get("test_lines") or 0) > 40 else ""
            lines += [f"   - Test code{more}:", "", f"   {f}{lang(a.get('test_rel'))}"] + \
                     [("   " + l) if l else "" for l in code.split("\n")] + [f"   {f}"]
        else:
            lines.append("   - Test code: not found in the run dir.")
        lines.append("")
    lines += ["<details>", f"<summary>More findings below the top 3 ({len(untested)})</summary>", ""]
    if not untested:
        lines.append("None.")
    for u in untested:
        lines.append(f"- {TIER.get(u.get('tier'), 'other')}"
                     + (" (below the top 3)" if u.get("why") == "below the top 3" else "")
                     + f": `{u.get('file')}:{u.get('line')}` {cell(str(u.get('problem') or '')[:200])}")
    lines += ["", "</details>", ""]
elif mstatus != "done":
    lines += [f"No review result: **{cell(plain(mstatus))}**" + (f" ({cell(mas.get('error'))})" if mas.get("error") else "") + ".", ""]
    if mstatus == "dry-done" and l3:
        plan = mas.get("plan") or {}
        lines += ["It fetched and prepared the PR and computed the l3.1 plan only"
                  + (f": {len(plan.get('jobs') or [])} review agents ({cell(', '.join(plan.get('jobs') or []))})" if plan.get("jobs") else "")
                  + ".", ""]
    elif mstatus == "dry-done":
        plan = mas.get("plan") or {}
        bits = [f"{plan['hunks']} diff hunks" if plan.get("hunks") is not None else None,
                ("agents: " + ", ".join(sorted({ROLE.get(r, r) for r in plan.get("lenses") or []}))) if plan.get("lenses") else None,
                ("test runner checks: " + ", ".join(f"{k} {str(v).lower()}" for k, v in sorted((plan.get("probes") or {}).items())))
                if plan.get("probes") else None]
        lines += ["It fetched and prepared the PR and computed the plan only" + (": " + "; ".join(b for b in bits if b) if any(bits) else "")
                  + ".", ""]
    if mas.get("note") and mstatus != "dry-done":
        lines += [f"Note: {cell(mas.get('note'))}.", ""]
    if mas.get("unfinished"):
        lines += ["⚠️ The workflow stopped polling before the review job ended.", ""]
else:
    roles = sorted({ROLE.get(r, r) for r in mas.get("lenses") or []})
    counts = mas.get("verdict_counts") or {}
    checks = ", ".join(f"{v} {VERDICT.get(k, 'no verdict')}" for k, v in sorted(counts.items()))
    lines += [f"{mas.get('n_candidates', 0)} candidate findings from the review agents ({', '.join(roles)}); "
              f"{mas.get('n_unique', 0)} after merging duplicates."
              + (f" Second-agent checks: {checks}." if checks else "")
              + f" {mas.get('n_alertable', len(alerts))} findings pass the alert rule; the top 3 are below.", "",
              "Each finding is a **model claim**, except where it says **Measured**.", ""]
    if mas.get("void_by_audit"):
        lines += [f"⚠️ The sandbox audit flagged the run ({cell(', '.join(mas.get('audit') or []))}). All findings of a flagged "
                  "run are withheld.", ""]
    if not alerts:
        lines += ["No finding passed the alert rule. This does not prove that the change is safe.", ""]
    for a in alerts[:3]:
        where = f"`{a.get('file')}:{a.get('line')}`" if a.get("file") else "(no location)"
        if not location_ok({"file": a.get("file"), "line": first_int(a.get("line"))}):
            where += " ⚠️ location not in diff"
        fam = a.get("families")
        lines += [f"{a.get('rank')}. **{cell(str(a.get('claim') or '')[:300])}** at {where} "
                  f"(score {float(a.get('score') or 0):.0f}" + (f", found by {agents(int(fam))}" if isinstance(fam, int) else "") + ")"]
        if a.get("trigger"):
            lines.append(f"   - Trigger: {cell(str(a.get('trigger'))[:300])}")
        if a.get("wrong_outcome"):
            lines.append(f"   - Wrong outcome: {cell(str(a.get('wrong_outcome'))[:300])}")
        lines.append(f"   - {tag_of(a)[1]}")
    if alerts:
        lines.append("")

lines += ["#### Reproduction of the top finding", ""]
if l3:
    lines += ["Not used: reviewer l3.1 writes and runs a test for each finding itself (see above).", ""]
elif fa is None and req.get("reproduce") is True:
    lines += ["Requested, but not started: the review has no finished result with a finding.", ""]
elif fa is None:
    lines += ["Not requested. Send `\"reproduce\": true` to start it (one agent, max $6).", ""]
elif fa.get("status") != "done":
    lines += [f"No reproduction result: **{cell(plain(fa.get('status') or 'not started'))}**"
              + (f" ({cell(fa.get('error'))})" if fa.get("error") else "") + ".", ""]
else:
    sig = fa.get("signature") or []
    kind = {"regression": "regression: fails on the PR, passes on the base",
            "new_feature": "new behaviour: fails on the PR, not with the same assertion on the base"}.get(fa.get("kind"))
    if fa_reproduced:
        lines += ["**Measured: the reproduction test fails as expected.** One agent wrote the test"
                  + (f" `{cell(fa.get('test_file'))}`" if fa.get("test_file") else "")
                  + f". Our harness ran it {fa.get('n_runs') or 2} times on the PR and on its base"
                  + (f" ({kind})" if kind else "") + ". That this test checks the finding is a model claim."]
        if sig:
            lines += ["", "Failure signature: " + "; ".join(f"`{cell(s)[:160]}`" for s in sig[:4])]
    else:
        lines += [f"Not reproduced by our harness ({cell(fa.get('why') or 'no reason given')})."
                  + (f" The agent said: {cell(fa.get('verifier_result'))} (model claim)." if fa.get("verifier_result") else "")]
    crit = fa.get("criteria") or {}
    checks = ", ".join(f"{CHECK.get(k, k)} {'yes' if v else 'no'}" for k, v in crit.items())
    lines += ["", f"Expected-behaviour check (code): {'ok' if fa.get('oracle_ok') else 'not ok'}." + (f" Checks: {checks}." if checks else ""), ""]

src = {"merge-ref": "GitHub's merge ref of the PR (the head merged into the base when the service fetched it).",
       "merge-commit": "the merge commit of the PR on the base branch.",
       "head-on-merge-base": "the PR head on its merge base (GitHub had no merge ref)."}.get(mas.get("source"))
lines += [
    "### Not checked",
    "",
] + ([f"- Only {len(files)} of {pr.get('changedFiles')} changed files were fetched (GitHub API page limit)."]
     if (pr.get("changedFiles") or 0) > len(files) else []) + [
    "- CI jobs in the two lists above, including e2e tests and Docker image builds. CI ran on the PR head commit, not on the merge commit.",
    "- Job steps that call external actions or only report (\"steps skipped\" in the table). Cache integrity of the shared pnpm store and turbo cache.",
    "- The CI plan uses n8n's current workflow files, not always the files at the PR's base commit.",
] + ([f"- The multi-agent review reads {src}"] if src else []) + ([
    "- Findings in the folded list: no test of them passed our checks, or they are below the top 3. Ideas that no test "
    "reproduced and ideas that the cost cap stopped.",
] if l3 else [
    "- Findings marked \"not disproved\": no test was run for them. Findings below the top 3, disproved findings, and findings "
    "that no second agent checked.",
]) + ([f"- Diff hunks that no general agent marked as checked: {mas.get('unchecked_hunks')}."]
     if isinstance(mas.get("unchecked_hunks"), int) else []) + (
    [f"- Agents stopped by the cost cap or the time limit (their findings are missing or not checked): "
     f"{cell(', '.join(mas.get('capped_agents') or []))}."] if mas.get("capped_agents") else []) + [
] + ([] if l3 else ["- Reproduction runs only for the top finding and only on request."]) + [
    "- The merge decision. This draft does not approve or block the PR.",
    "",
    "### Trail",
    "",
]
job = [f"job {mas['id']}" if mas.get("id") else None, f"key {mas['key']}" if mas.get("key") else None,
       f"commit `{str(mas['sha'])[:10]}`" if mas.get("sha") else None,
       f"cost {usd(mas.get('usd'))} (CLI list price, subscription)" if usd(mas.get("usd")) else None,
       f"time {mas['secs']} s" if mas.get("secs") is not None else None,
       f"prompt {mas['prompt_sha']}" if mas.get("prompt_sha") else None, f"run.py {mas['run_sha']}" if mas.get("run_sha") else None,
       f"reviewer l3.1, code {mas['code_sha']}" if l3 and mas.get("code_sha") else None]
if any(job):
    lines.append("- Multi-agent review: " + ", ".join(j for j in job if j))
qw = (mas.get("quota_start") or {}).get("W")
if l3:
    lines.append(f"- Limits: ${mas.get('cap_usd', 14)} per PR (reserve-based: $13 for agents and provers, $1 for duplicate "
                 f"checks); capped agents: {cell(', '.join(mas.get('capped_agents') or [])) or 'none'}"
                 + (f"; weekly quota at start {qw:.2f}" if isinstance(qw, (int, float)) else ""))
else:
    lines.append(f"- Limits: ${mas.get('cap_usd', 40)} per PR (reserve-based; agents, duplicate merging and reproduction count); "
             f"${mas.get('agent_usd', 6)} per agent (as evaluated); capped agents: "
             f"{cell(', '.join(mas.get('capped_agents') or [])) or 'none'}" + (f"; weekly quota at start {qw:.2f}" if isinstance(qw, (int, float)) else ""))
if fa:
    fj = [f"job {fa['id']}" if fa.get("id") else None, f"cost {usd(fa.get('usd'))}" if usd(fa.get("usd")) else None,
          f"item {(fa.get('item') or {}).get('id')}" if (fa.get("item") or {}).get("id") else None]
    if any(fj):
        lines.append("- Reproduction: " + ", ".join(j for j in fj if j))
if limits:
    lines.append(f"- CI limits: max {limits.get('maxJobs')} jobs, budget {limits.get('budgetMinutes')} min, "
                 f"max {limits.get('jobTimeoutMinutes')} min per job")
if trail.get("execution"):
    lines.append(f"- n8n execution {trail.get('execution')}" + (f", started {trail.get('startedAt')}" if trail.get("startedAt") else ""))

stamp = "".join(ch for ch in str(trail.get("startedAt", "")) if ch.isdigit())[:14] or "run"
summary = {
    "pr": pr.get("number"),
    "jobsRun": len(results),
    "jobsFailed": [r.get("name") for r in failed],
    "notReached": not_reached,
    "ciClean": ci_clean,
    "envFailure": env_failure,
    "ciStatus": status,
    "stub": stub,
    "masStatus": mstatus,
    "masAnswered": mstatus == "done",
    "masAlerts": len(alerts),
    "masConfirmedByExecution": len(confirmed),
    "dryRun": mstatus == "dry-done" or dry_ci,
    "faStatus": fa.get("status") if fa else None,
    "faReproduced": fa_reproduced,
}
prefix = "STUB-" if stub else "DRY-" if mstatus == "dry-done" else ""
return [{"json": {"comment_md": "\n".join(lines) + "\n", "file_name": f"{prefix}pr-{pr.get('number')}-mas-{stamp}.md",
                  "summary": summary}}]
