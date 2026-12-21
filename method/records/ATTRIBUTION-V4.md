# Attribution v4 experiment (defect gate and pre-image verifier): design

Version names: see [RESULTS.md](../RESULTS.md#version-names). Attribution v3 is the current attribution check. This
experiment stopped after its pre-check (see the pre-check result at the end).

Date: 2026-10-26. Cost of this design work: $0 (git, stored outputs, read-only checks of code; no model call).
Design data: the first set only (`newset/`, v3 outputs `results-*-newset-*`, `review-newset-labels/`), and the dev and holdout files.
I did not open the fresh set.

## 1. Goal

v3 has good precision on the judge path, but it answers few fixes. v4 must answer more fixes at about the same precision. The target is a precision of 0.8 or more on the NEW answers.

## 2. Why v3 abstained on the first set

The first set has 227 kept fixes. v3 ran on 179 of them, answered 65 and abstained on 114. It did not run on 48 fixes. Total abstentions: 162.

### 2a. Stage that stopped (all 162, from stored outputs)

| Class | Count | Note |
|---|---|---|
| No SZZ candidate in the window (v3 did not run) | 48 | blame finds only code from before 2026-07-01 |
| Judge runs agree, but no run says "high" (low confidence) | 84 | the pick is older than the window in 26 of these, and in the window in 58 |
| Judge says "none of these", or the validator rejects the claims | 22 | 21 + 1 |
| Judge runs disagree (2-1-0 split or a single vote) | 8 | 3 + 5 |
| Total | 162 | |

In all 114 abstentions where v3 ran, the agent also ran, but its answer did not pass the v3 shortcuts.
Commits without a PR are not a cause: only 11 of 4,608 blamed old lines in the 114 abstentions come from a commit without a PR number. No fix has most of its lines from such commits.

### 2b. Root cause (sample of 23 abstentions, code check by hand with git)

The sample is stratified: 12 judge majorities with no "high" run, 4 "none of these", 2 splits, 3 fixes that v3 did not run, and 2 majorities older than the window.

| Root cause | Count | Share |
|---|---|---|
| Answerable in the window (a culprit merged on or after 2026-07-01 that we can find) | 7 | 30% |
| Culprit older than the window (the in-window pick only moved or touched the code) | 8 | 35% |
| No culprit (missing code that never existed, upstream library gap) | 4 | 17% |
| Not a bug fix (copy rename, design alignment, tooling only) | 3 | 13% |
| Unsure | 1 | 4% |

Most abstentions were correct. About 70% of the sample has no in-window culprit.

### 2c. Facts that shape v4

- Judge majorities with no "high" run, in the window: 4 OK, 4 WRONG, 2 UNSURE out of 10. You cannot accept them as they are. Dev and holdout give the same result: 3 of 3 runs at "medium" give a precision of 0.61 (19 of 31, developer-named labels).
- All 4 WRONG cases have the same failure: **the defect was already present at the parent of the pick.** The pick only refactored, moved or extended the code. The blind code check uses this same test.
- The v3 agent shortcuts are weak on code-checked labels: "agent high" is 5 of 7, and "agent medium trigger" is 4 of 12. The judge-high path is 35 of 39.
- 4 of the 16 WRONG answers of v3 on the first set are not bug fixes (a design change, a copy change, a deprecation refactor, and a changed requirement).
- The judge often says "medium" because the candidate diff is cut at 5,000 characters and the faulty line is not visible.

## 3. Changes (3)

### Change 1: defect gate (`gate_v4.py`)

- What it does: before attribution, it decides if the fix repairs a defect. A **rule** ($0) removes fixes that change only tooling or test files. Lock files and dependency pins stay in the path, because a version pin can repair a real defect. A **short model call** (no tools, no candidates) classifies the fix as `defect_repair`, `feature`, `design_or_copy`, `refactor` or `tooling_or_test`. The fix leaves the denominator only at confidence "high" with a non-defect kind. If there is doubt, the fix stays in the path.
- Why it is general: a change with no wrong behaviour has no culprit. This is true for any repository that uses the "fix" prefix for more than defect repairs. The kinds are standard change types and do not come from specific fixes.
- Effect on the first set: the sample suggests about 13 to 17% of the abstentions leave the denominator (about 20 to 28 fixes). It also blocks up to 4 of the 16 WRONG v3 answers. The rule alone removes 1 fix ($0).

### Change 2: pre-image verifier for every proposal that v3 does not accept (`verify_v4.py`)

- What it does: one call per proposal. The evidence comes from git ($0 to build):
  - a map of the fix's old lines, with blame (the pick, another PR, or a commit without a PR; PR numbers stay hidden);
  - the pick's diff, with the hunks that add the blamed lines first (this fixes the problem of cut evidence);
  - facts about the code at the pick's parent: if each fix file existed; if each non-generic old line already existed in non-test code, and if the pick removed it in another place (a move or copy);
  - each function that the fix changes, as it was at the pick's parent.
- The verifier answers `defect_repair`, `present_before_P` (yes/no/unclear), `role` (writer, trigger, mover, caller_only, unrelated), a quote, and a confidence.
- Accept rule: defect_repair is true, present_before_P is "no", role is writer or trigger, confidence is "high", and the quote is a real line of the pick's diff. **Two runs must both accept.** Run 2 runs only after run 1 accepts.
- Targets: the judge's majority pick when no run says "high". If the judge has no majority, the agent's pick is the target. Picks older than the window get no paid call (they are out of scope; use `--verify-older` to change this).
- Why it is general: this is the test that the blind code check applies to every pair ("did the defect exist before B?"). It is also the mechanism behind all WRONG cases in the sample. It uses no file names, no PR numbers and no fix-specific patterns.

### Change 3: one acceptance standard, and the agent only where the judge has no pick (`cascade_v4.py`)

- What it does: it removes the v3 shortcuts "agent high" and "agent medium + trigger". Every answer that is not a judge-high majority must pass Change 2. The agent runs only when the judge has no majority pick (30 of 179 fixes on the first set). v3 ran the agent on all 135 judge abstentions. The judge-high path and the trigger hunt do not change.
- Why it is general: it puts all weak evidence through one check. It does not add a separate threshold for each stage.
- Effect: precision goes up on the old agent answers (9 of 19 OK in v3), and the agent cost goes down by about 75%.

### Options I did not use

- Third judge run on 2-1 splits: only 8 fixes, and the split picks in the sample are mostly wrong.
- Widen the candidates to callers and new consumers: one sampled fix needs this, but its trigger is not in the current pool. A new search gives many weak candidates, so the risk of guesses is high.
- Run on the 48 fixes with no blame candidate: their pools hold in-window PRs, but the sample shows the culprits are older or absent. This adds cost and gives a high risk of guesses.
- Deeper blame through moves and renames: in the sample, this finds mostly OLDER culprits. So it removes wrong answers but does not add in-window answers. The move/copy fact in Change 2 uses the same idea.

## 4. Estimated effect on the first set ($0, from stored outputs and the sample)

Verifier targets in the window: 90. Of these, v3 abstained on 73 (58 judge majorities, 15 agent picks) and answered 17 through the agent stages.

| Item | v3 (code-checked) | v4 estimate (central, range) |
|---|---|---|
| Denominator (fixes run) | 179 | about 154 (gate removes 20 to 28) |
| In-window answers | 59 | about 63 (58 to 70) |
| Correct | 45 (0.76) | about 58 (52 to 62) |
| NEW answers (v3 abstained) | - | about 21 (15 to 28), precision about 0.83 (0.74 to 0.93) |
| Coverage (answers / denominator) | 33% | about 41% (37 to 45%) |

Assumptions:
- About 45% of the in-window majority picks are right (from the sample).
- The two-run verifier keeps 50 to 70% of the right picks and accepts 5 to 15% of the wrong ones.
- The gate catches 2 or 3 of the 4 non-fix WRONG answers.

The verifier rates are NOT measured. They are the main uncertainty. Only a fresh-set check can give the true values.

## 5. Cost per fix (subscription; 1% of the weekly limit is about $12.5, from the first-set run log)

| Stage | v3 | v4 |
|---|---|---|
| Gate (all fixes) | - | about $0.02 |
| Judge 2 to 3 runs | about $0.27 | the same, only on fixes that the gate keeps |
| Agent | about $0.43 x 75% of fixes | about $0.43 x 17% of fixes |
| Verifier (in-window proposals; run 1 sonnet about $0.06, run 2 opus about $0.30 only after run 1 accepts) | - | about $0.06 x 66% + $0.30 x 33% of fixes |
| Total per fix (full run) | about $0.63 (0.05% of the weekly limit) | about $0.48 (0.04%) |
| First-set size (179 fixes) | $113 (9%) | about $86 (7%) |

## 6. Review round 1: changes after two reviews (2026-10-26, $0)

Both reviewers said "go after fixes". I applied all 12 items:

1. **Guards.** I copied spend, quota, guard and chunked from `newset_attr.py`. Stop at W >= 0.78. Wait for the reset at H >= 0.55. The hard stop `--cap` (default $150) uses the sum of `usd` in all `results-v4-*<name>*` files. Every paid stage runs in chunks of 30, with a guard before each chunk.
2. **File names.** v4 writes only `results-v4-*` files and `v4-*` reports in `attr-judge/`. It never writes into the set folder. The `--reuse-v3` flag is explicit: with it, v4 READS the v3 judge, agent and hunt rows of the same name (read-only), and runs only the rows that are missing.
3. **Verifier runs.** Run 1 uses sonnet and evidence variant 1. Run 2 uses opus and evidence variant 2, which has another section order and shows the line owners only as dates (no "P" labels). The two runs are NOT independent: they get the same facts and the same question. The report gives the run-1-alone result next to the 2-run result (`run1_alone`, `verified_run1_only_extra`, check kind `NEW_RUN1_ONLY`).
4. **Agent pick.** If an agent row has a pick that is different from the judge pick, v4 verifies the agent pick too. If exactly one pick is accepted, v4 answers with it. If two different picks are accepted, v4 abstains (`conflict`).
5. **Gate.**
   - (a) The gate text only removes PR references. It does not remove sentences.
   - (b) The two prompt lines that came from seen fixes are now general definitions.
   - (c) The report gives coverage against the FULL denominator first.
   - (d) Each gate removal of a fix that v3 answered becomes a check item (`GATE_REMOVED_v3_answer`).
6. **Check pairs.** `v4-check-items-<name>.jsonl` holds shuffled pairs with neutral IDs: NEW, LOST, CHANGED (both picks), gate removals, run-1-only answers, and decoys (about 1 per 3 pairs, from the same fix's judge pool). The kinds are only in `v4-check-key-<name>.json`.
7. **Blame.** The line map shows two owners for each line: plain blame (`-w`) and move-aware blame (`-w -M -C`, the flags of `pool.py`). The "already existed" count is given separately for the lines that the pick last wrote and for the other lines.
8. **Quote check.** For a writer, the quote must be an ADDED line in a hunk of a file that the fix changes. For a trigger, the quote can be any added or removed line, because a trigger often changes another file. For both roles, the quote must have 20 characters or more, or be equal to a whole normalized line.
9. **Dates.** The merge date comes from the PR metadata (`mergedAt`) first, then from the commit date, as in v3.
10. **Errors.**
    - An error row is retried once.
    - A proposal still pending after the retries becomes an abstention with the reason `verify_missing`.
    - When no judge rows exist, the result is `no_judge_rows` (no KeyError).
    - A pick that is not in the fix parent's ancestry gives the reason `not_ancestor`, not `older_origin`.
11. **Pre-check plan.** See Section 8a (I did not run it).
12. **Set argument.** `--set` and `--name` are required. The driver reads the set only through these arguments.

New routing on the first set with `--reuse-v3` ($0 replay): there are 118 verifier run-1 targets in the window (75 judge picks, 43 agent picks that are different from the judge pick). There are 36 fixes with only older picks (`older_origin`). The extra agent targets come from v3 agent rows. In a run without reuse, the agent runs only where the judge has no pick, so there are fewer agent targets.

## 7. Files (new; no v3 file changed)

- `attr-judge/gate_v4.py`: Change 1 (rule, prompt, parser, `not_a_fix`). Use `--dry <sha>` to see the prompt.
- `attr-judge/verify_v4.py`: Change 2 (evidence builder, prompt, parser and quote check, `accepted`). Use `--dry <sha> <pr>` to see the evidence.
- `attr-judge/cascade_v4.py`: Change 3 (`decide`, `final`, `verify_targets`).
- `attr-judge/newset_v4_attr.py`: the driver. Modes:
  - `--replay` ($0): routing on stored rows.
  - `--dry N` ($0): it builds the prompts and gives their sizes.
  - `--report` ($0): it writes the reports and the check pairs.
  - `--run [--stage gate|judge|agent|hunt|verify|report] [--cap USD]` (PAID; subscription CLI only).
  It writes `results-v4-*`, `v4-attribution-<name>.jsonl`, `v4-report-<name>.json`, `v4-check-items-<name>.jsonl` and `v4-check-key-<name>.json`.
- `attr-judge/precheck_v4.py`: the verifier pre-check on dev and holdout (`--dry` $0, `--run` PAID, `--score` $0).
- `attr-judge/test_v4.py`: 28 tests at $0. There is at least one test for each review item. A model call makes the run fail. Status: all pass.

## 8. Overfit check

All three changes come from bug classes and check types, not from seen fixes. The gate kinds are general change types. The verifier asks the generic question "was the defect present before P" and gets its evidence from git. Change 3 removes rules; it adds none. No file path, package, PR number or text pattern from the first set is in any prompt or rule. The tooling regex lists only common config files. I tuned no thresholds on the sample: "high" and "both runs agree" are fixed choices, made before any measurement.

## 9. Pre-check and how to measure on a fresh set

### 9a. Pre-check (before the fresh set; not run)

- Items: the judge majorities with no "high" run in the stored dev and holdout rows. There are 72 items (59 dev, 13 holdout). With the developer-named labels, 32 are right and 40 are wrong.
- Command: `python3 precheck_v4.py --run`, then `--score`.
- Cost estimate: $15 (about 1.2% of the weekly limit), for run 1 on 72 items and run 2 on about 50% of them.
- Pass rule:
  - 2-run precision is 0.75 or more on these labels;
  - at least 30% of the right picks are accepted;
  - at most 15% of the wrong picks are accepted.
- The developer labels are strict, and some "wrong" picks are good writers. So this check is conservative.
- If the pre-check fails, do not run the verifier on the fresh set. Keep only Changes 1 and 3.

### 9b. Targets for the fresh set (registered before the run)

- At least 15 NEW answers (2-run verified). If there are fewer, the result is "not enough data", not a pass.
- The precision of the NEW answers is 0.80 or more, AND its Wilson 95% lower bound is 0.55 or more. Examples: 16 of 20 gives 0.58 (pass); 12 of 15 gives 0.55 (pass); 15 of 20 gives 0.53 (fail).
- Report the run-1-alone precision next to the 2-run precision. Do not use run 1 alone to pass.

### 9c. Fresh-set run

1. Run v4 with `--reuse-v3` on the set where v3 results exist. Do this only after approval: it is paid. Cost estimate for 135 fixes:
   - gate $2.7;
   - verifier run 1: about 89 x $0.06 = $5.3;
   - verifier run 2: about 45 x $0.30 = $13.5;
   - judge, agent and hunt rows: reused, $0;
   - total about $22 (about 1.8% of the weekly limit).
2. NEW answers are the v4 answers at stage `verified` where v3 abstained. Also list LOST answers (v3 answered, v4 did not) and GATE removals.
3. Use the same blind code check as `review-newset-labels/` (two code-based reviewers, adjudication for disagreements, strict-majority WRONG). Mix in decoys: for about 1 in 4 items, use a wrong PR from the same fix's pool. The reviewers do not know which items are decoys or which version gave an answer. If the reviewers accept more than 20% of the decoys, the check is not valid.
4. Report:
   - the precision of the NEW answers (target 0.8 or more);
   - the precision of all v4 answers against v3;
   - coverage with the gate denominator and with the full denominator;
   - the gate precision on 10 code-checked removals (if it is below 0.9, turn off the model part of the gate).
5. If the precision of the NEW answers is below 0.8, keep v4's gate and Change 3, and leave the verified answers out. Do not tune the verifier on the fresh set.

## 10. Open risks

- The verifier rates are not measured (see Section 4). The 0.8 target can fail.
- Reviewers can disagree on trigger-only answers (an exposure that old code depended on). This depends on the label standard, not on the system.
- The gate model can call a real UI defect a "design" change. To prevent this, the gate needs "high" confidence, and the fresh-set audit measures it.
- The two verifier runs share the evidence facts, so their errors can be correlated. The 2-run filter is a second check, not an independent vote.
- The opus price for run 2 is an estimate. The `--cap` limit and the guard stop the run if the cost is higher.

## 9. Pre-check result (2026-10-26, $3.41, about 0.3 % of the weekly limit)

Items: 72 dev + holdout judge majorities without a "high" run (developer-named labels: 32 right picks, 40 wrong).

| | right picks accepted | wrong picks accepted | precision |
|---|---|---|---|
| verifier run 1 alone | 6 of 32 | 3 of 40 | 0.67 |
| 2 runs (sonnet + opus) | 4 of 32 | 1 of 40 | 0.80 |

Decision (by the registered targets): stop. The verifier is safe but accepts only 1 in 8 right picks, so a fresh-set run
would give about 2-3 NEW answers, far below the registered minimum of 15. No fresh-set v4 run.
Finding: most v3 abstentions are correct (culprit older than the window, no culprit, or not a bug fix; 7 of 23 sampled
abstentions were answerable). v3 stays the production attributor.
