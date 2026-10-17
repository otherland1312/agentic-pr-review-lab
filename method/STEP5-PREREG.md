# STEP5-PREREG: pre-registration of step 5 (build 2026-10-15)

STATUS: Frozen 2026-10-15 before the first paid call (hash file not included).
Binding: IMPROVE-DECISION sections 3 (step 5) and 4, PLAN-DELTA-DECISION sections 4 and 7, DETECT-PREREG, USER-DECISIONS
2026-10-15 (option A: l1 + l2a + single-agent baseline after the HOLD of the mutant screen). Style: Simplified Technical English.
Hashes: review/STEP5-HASHES.json (F3). The author read no step-1 verdict, no fix text and no clean-PR content.

## 1. Set (review/STEP5-DRAW-RULE.md, written before the draw; step5-set.json)
- Bug PRs: the 23 non-slice PRs that v3 traced to a fix (automatic) (checkattr-report.json). Fixes that count: the 24 fixes that v3 attributes to
  these PRs. The 37-PR decisive commitment (DETECT-PREREG section 7) is checked by code.
- Clean PRs: 10, drawn by code in decisive order (seed string '20261012-detect-decisive|'), pool = check-set clean PRs minus
  slice (19), dev/test sets, splits.json, mutant hosts, guard PRs, walked hosts and any PR with an out*/ dir.
- Run order: one decisive order over all 33 PRs. Pair batches of 3 PRs: l1, then l2a and baseline on the PRs that l1 finished.

## 2. Arms (run_step5.py; run.py, prompts_l1.py, prompts_l2a.py, single_agent.py unchanged; runtime patches only)
- l1: skeleton (mapper, GEN-1, GEN-2, GEN-fill by the coverage ledger, L-contracts, L-logic), WITH refuters (top 16),
  base S0 out-s0-step5/. This is NOT the full l1. Every report says "l1 skeleton configuration".
- l2a: the same skeleton with prompts_l2a.py (F2), S0 out-s0-step5-l2a/ (base S0 + "Peer sites", min_sib 2), the l1 mapper
  of the same PR (shared mapper, asserted), refuters get the base s0.md (D5). REFUTER_SYS is equal in both arms.
- baseline: one agent (single_agent.SYSTEM + PROMPT unchanged), same model (claude-opus-5-5), effort high, same sandbox and
  /pr files as the refuter (base S0), no refuter, no dedup. Limits: $7.5 and 150 turns per PR (cost-matched to the l1
  skeleton incl. mapper, $7.49 per guard PR). Top 3 alerts by reviewers/single_agent.ranked.
- M4: NO (m4-decision.json). error_max_turns is reported per arm. GEN-J: OFF.

## 3. Stops and caps
- Before each PR and every 60 s: Q2 (H <= 0.55) and Q3 (W < 0.85); no new container at W >= 0.78 (week-2 default).
  Operator setting STEP5_W_STOP=x: container stop x, Q3 max(0.85, x). --w-now (from /usage) is mandatory for a paid run.
  An old quota reading never stops running agents; a fresh reading still does.
- Batch rule: a batch starts only if W_now + batch estimate (guard-PR rates, $15 per 1 % W) < W_STOP and every arm cap holds
  with the batch. Inside a started batch, l2a and baseline stop only at Q3 (0.85), the cap or the disk guard. After a batch,
  all 3 arms must be done for every batch PR, else the runner stops (rc 4). A skipped PR gives a non-zero rc.
- Disk guard: no new container below 15 GB free on /home.
- Cost cap per arm (projected = spend + reserved budgets + $1 dedup per running MAS PR + $20 margin): l1 $300, l2a $300,
  baseline $300. --cap may only lower a cap. A stop affects new containers only; running agents finish.
- A resumed PR: its old FAILED marker is renamed; FAILED / INFRA count only if newer than summary.json.
- If the projection passes the week stop: cut order of IMPROVE-DECISION section 3 (step 6 first; then `--exists-only`:
  bug PRs only with a step-1 "exists" label, all 10 clean PRs and the baseline stay; then ITER after step 5). Unrun PRs are
  reported by count. Resumable per PR (summary.json); one manifest per run (model, image, shas, F3 state, W, caps).
- Paid runs need F3 frozen and equal hashes; subscription only (no ANTHROPIC_* variable; mx-egress OAuth).

## 4. Judge (judge_step5.py)
- Frozen judge of reviewer-eval/evaluate.py (JUDGE text, claude-opus-5-5, effort low). Prompt = the evaluate.judge prompt:
  top-3 alerts of the PR (file, line, problem, severity, confidence) + fix_text(fix), one item per counted fix.
- Hit = "yes" on >= 1 counted fix. "partial" goes in a second line. An identical prompt gets the cached decision (so judge
  noise stays out of the paired comparison). The job name has a hash of the todo items (no old answer by item id).
  F3 also freezes the sha256 of the 24 fix texts (code computes it). Second line "all candidates (pre-refuter)" (level
  "cand"; not the "all alert-level" line of the external comparison (not included)): all candidate clusters (MAS) / all findings (baseline); it never decides.
- Null control (evaluate.null_judge semantics): each FLAGGED bug PR against one fix of a different set PR with no shared fix,
  same package when possible; one seed for all arms, so every arm gets the same pair per PR.

## 5. Scoring (score_step5.py; constants THRESHOLDS)
- Denominators in every report: (a) hits / 37 non-slice labels (PRs not run = miss; lower bound); (b) hits / 23;
  (c) hits / step-1 "exists" (a hit counts only on a fix whose step-1 category is changed-code, seam or stated-goal); code
  class and stated-goal the same way. Never (c) alone. Label counts: non-slice 23 / 11 / 3; all 45: 27 / 14 / 4.
- Step-1 categories: score_step5.py reads attr-judge/step1/final.jsonl only with --after-f3 and F3 frozen.
- Wilson 95 % per arm. Paired difference: Newcombe method 10 on the PRs done in both arms. Paired table per PR.
- Keep rule l2a over l1 (IMPROVE-DECISION section 4, exact): d_exists >= +2 AND d_code >= 0 AND unreproduced flagged clean
  PRs l2a <= l1 + 1 (of 10) AND cost (mean $ per paired PR, mapper subtracted in both arms) <= 1.15 x l1 AND health
  (parse_fail + agent_errors + infra + audit) <= l1 + 1. Exists n < 12: descriptive only. Gain only outside the code class:
  "M1 effect only". Interval of the paired difference includes 0: the application text says "no measured improvement".
  If the outcome changes with "partial" as a hit: DEFINITION-SENSITIVE in the first line; the owner decides.
- False alarms (10 clean PRs): strict count (>= 1 top-3 alert) for all three arms. Unreproduced (DD G-FA-d rule): l1 alert =
  unreproduced; l2a top-3 alert shared with l1 (same file, line +-10), not verified (cap) or not reproduced = unreproduced.
  Frozen FA verifier (fa_verify.py) on l2a-only clean alerts, cap $40. A PR that already counts (shared alert) gets no
  item; one item per PR first; a PR stops at its first non-reproduced item. Precision of top-3 = reproduced / verified.
- Health guard: on the PRs done in both l1 and l2a; failed attempts caused by quota do not count.
- Baseline: descriptive only (l1 vs baseline, l2a vs baseline on (b)). Also: cost per arm, error_max_turns per arm, null
  control, not-run counts, pre-existing channel counts (never ranked, alerted, judged or counted).
- Human audit: shared step-5 pool of 6 (with the external comparison, not included): first the keep-rule items, max 4 (discordant hits l1-only /
  l2a-only, then l2a-only unreproduced clean alerts, sha256 order), then the items of the external comparison (not included).
  Report agreement as k of n.

## 6. Owner choices (recorded 2026-10-15) and deviations from the plan text
1. Baseline budget $7.5 per PR (cost-matched, stronger baseline), not the "about $1.5 per PR" estimate in IMPROVE O8. Owner OK.
2. FA cap $40 (coordinator, fix round F8).
3. The clean pool also excludes the 36 walked mutant hosts (no agent saw them). Owner OK.
4. The judge cache is shared across arms (identical prompt = identical decision); as evaluate.py and judge_detect.py.
5. The draw is frozen: `order` and `draw` refuse to run again (step5-set.json exists).
