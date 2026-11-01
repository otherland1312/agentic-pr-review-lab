# Results

Status: 30 October 2026. This file gives aggregate numbers only. Two records hold per-PR rows (public PR numbers and
titles): [records/ceiling/RESULT.json](records/ceiling/RESULT.json) (with grader reasons, which are model text) and
[records/GONOGO-L3V3.json](records/GONOGO-L3V3.json) (verdicts and cost). Other per-PR rows, judge reasons and fix
text are not published.

General rules for all numbers below:

- All reviewer results are an **offline replay of merged PRs**. No author saw an alert of our reviewer.
- All judges, label reviewers and audits are **Opus models**. No human checked the hits yet.
- cubic\* = cubic as configured at that date; public data only. We use no cubic comment text and no author names.
- Intervals are 95 %: Clopper-Pearson (CP) for recall, Wilson for precision, exact Poisson for "per 100 PRs".
- Cost is subscription use, priced at list price. No API key was used.

Names:

- **Reviewer v4** = the current reviewer (frozen 26 Oct 2026). It is reviewer v3 plus a spread rule over 10 general
  bug classes, two risk lenses (INTENT = stated job against behaviour; UI-TEXT = what the user sees), and a cap of 3
  shown comments per PR. Design: [records/DESIGN-L3V1.md](records/DESIGN-L3V1.md).
- **Reviewer v3** = the earlier test-backed reviewer: a prover agent writes a test for each idea, and the harness runs
  it on the PR tree and on the base tree. All versions: see [Version names](#version-names).
- **Hit** = the frozen judge (`judge_l3.py` on top of `judge_step5.py`) gives grade 2: an alert names the bug that the
  later fix repaired. **Partial** = grade 1.
- **Set 1**, **set 2** = fresh sets of bug PRs, merged after the model's training cutoff, not used for design.
  The attribution system traced each later fix to the bug PR.

### Version names

The code keeps the internal names. This table maps them. The files and folders keep their names.

| Name in the docs | What changed | Code name | Main files |
|---|---|---|---|
| Reviewer v1 | first multi-agent reviewer: mapper, generators, lenses, refuters | l1 | `reviewer/run.py` (`MX_VARIANT=l1`), `prompts_l1.py` |
| Reviewer v2 | v1 with improved prompts | l2a | `prompts_l2a.py`, `run_step5.py` |
| Reviewer v3 | test-backed: a prover writes a test per idea; replay on PR and base | l3 | `l3_run.py`, `prompts_l3.py`, `l3_dossier.py`, `judge_l3.py`, `newset_run.py`, `fresh_run.py`, `tests_l3.py` |
| Reviewer v4 (current) | v3 plus bug-class spread, INTENT and UI-TEXT lenses, top-3 cap | l3.1 | `l3v1.py`, `prompts_l3v1.py`, `prcheck_l3v1.py`, `fresh_run_v1.py`, `tests_l3v1.py`; `method/records/DESIGN-L3V1.md` |
| Reviewer v5 experiment (failed) | v4 plus repeated idea runs, effort max, caller and callee context | l3.2 | `l3v2.py`, `prompts_l3v2.py`, `fresh_run_v2.py`, `tests_l3v2.py`; `method/records/DESIGN-L3V2*.md` |
| Reviewer v6 experiment (NO-GO) | v4 plus a repo explorer agent that writes a short, code-checked brief of facts outside the diff | l3.3 | `l3v3.py`, `prompts_l3v3.py`, `fresh_run_v3.py`, `tests_l3v3.py`, `tests_fresh_v3.py`, `run_w92.py`; `method/records/DESIGN-L3V3.md`, `L3V3-ADJ.md`, `GONOGO-L3V3.json` |
| Reviewer v7 experiment (NO-GO) | v4 plus two more independent runs of all idea agents, rank by run agreement | l3.4 | code not in this repo; `method/records/DESIGN-L3V4.md`, `L3V4-ADJ.md`, `GONOGO-L3V4.json` |
| Attribution v1 | single model judge (a baseline on the holdout) | v1 | not in this repo |
| Attribution v2 | model judge over a candidate pool (the baseline of the v3 round) | v2 | `attribution/judge_v2.py` |
| Attribution v3 (current) | v2 plus bug fixes, an agent rule with a code-validated trigger, and a trigger hunt | v3 | `attribution/cascade_v3.py`, `judge_v3.py`, `agent_p3.py`; `method/records/ATTRIBUTION-ROUND-v3.md` |
| Attribution v4 experiment (stopped) | defect gate and pre-image verifier | v4 | `attribution/cascade_v4.py`, `gate_v4.py`, `verify_v4.py`; `method/records/ATTRIBUTION-V4.md` |

Note: in reviewer file names, `_v1`, `_v2` and `_v3` (for example `fresh_run_v1.py`) mean revisions 1, 2 and 3 of
reviewer v3, so reviewer v4, v5 and v6. In the n8n request, `"reviewer": "l3.1"` selects reviewer v4.

## 1. Reviewer v4 (current) on set 2 (pre-registered)

Set: 24 bug PRs, merged 22 Jul - 20 Oct 2026. The reviewer, judge and analysis were frozen by hash before the run.
Rule written before the run: primary = hits on all alerts, with CP 95 %. Secondary = hits in the shown top 3, and
comments per PR. With n = 24, a difference of about 2 hits from the v3 rate (11 of 39) is noise.

| Measure | Result | 95 % CP |
|---|---|---|
| All alerts (primary) | **9 of 24 (38 %)** | 19-59 % |
| All alerts, hit with a replay test | 8 of 24 (33 %) | 16-55 % |
| Top 3 shown (secondary; own judge run on the shown text) | 6 of 24 (25 %) | 10-47 % |
| Partial hits | 2 (all alerts), 2 (top 3) | |
| Comments per PR | 8.25 (all), 2.96 (top 3) | |
| Hits lost by the top-3 cap | 4 of 9 | |
| Judge null control (alerts paired with an unrelated bug) | 0 "yes" of 24 | |
| Cost | $8.27 per PR; run $198.5 | |

Reading:

- v4 does not show a better recall than v3 (28 %). The difference is within noise.
- The gain is fewer shown comments (about 3 instead of about 8) at a lower shown recall.
- The top-3 count (6) comes from a separate judge run on the shown comments. Their merged text covers one more bug
  than the mapping from the all-alerts judge (5).
- Label quality of this set: see section 4. The set uses the attribution variant with the fallback rule
  (precision 0.83).
- Cost in weekly limit: about 0.5 % per PR. This is scaled from the set-1 rate ($240.6 = 14.2-16.0 %).

## 2. Reviewer v3 on set 1

Set: 53 bug PRs, labelled by the attribution system. The reviewer, judge, set and analysis plan were frozen by hash
before the run. Blind Opus code reviewers removed 14 labels before the result was opened. Denominator 39.
Amendments during the run (a higher total cost cap, the label check) are recorded with date and reason in the plan.

| Measure | Result | 95 % CP |
|---|---|---|
| Hits (Opus judge), all shown alerts | **11 of 39 (28 %)** | 15-45 % |
| With the 5 partial hits counted | 16 of 39 (41 %) | 26-58 % |
| Hits with a replay test | 11 of 11 | |
| Shown alerts per bug PR | mean 7.15, median 7, max 15 | |
| Judge null control | 0 "yes" of 53 PRs | |
| Cost | $6.17 per PR (median $6.60, max $8.92); total $240.6 = 14.2-16.0 % of a weekly limit | |

Where the 28 misses were lost: no matching idea 25, test gate 1, proof 1, intent check 1.
So the idea stage is the main loss, not the test stage.

Overfit: on its design PRs, v3 found 15 of 23 (65 %). On set 1 it found 28 %. We report the drop as overfit.

Survivorship: these 39 bugs got through human review and cubic\*. cubic\* named 0 of the 39 (5 partial). This number
does not measure how many bugs cubic finds, because the set holds only bugs that got through.

## 3. Head-to-head on 76 other merged PRs (reviewer v3)

Setup: 76 merged PRs. Each system reviewed the commit that cubic\* reviewed first. Same rule for both: a comment counts
when the author later changed those lines before merge, AND the judge says that the change repaired the named defect.
The authors saw cubic comments. They never saw our alerts. This favours cubic.

| Measure | reviewer v3 | cubic\* |
|---|---|---|
| Comments | 332 (4.37 per PR) | 114 (1.5 per PR) |
| Comments on lines that changed before merge (judged) | 138 | 85 |
| Repaired defects (distinct spots) | 48 | 34 |
| Per 100 PRs (exact Poisson) | 63 (47-84) | 45 (31-63) |
| Per 100 PRs (bootstrap over PRs) | 63 (41-88) | 45 (24-70) |
| PRs with at least one | 25 of 76 (CP 22-45 %) | 20 of 76 (CP 17-38 %) |
| Share of comments that were a repaired defect | 14 % | 30 % |
| Repaired defects with a replay test | 42 of 48 | |
| Model audit of all catches (an agent reads the code before and after) | the audit agent agreed on 41, not on 6, unsure on 1 (of 48) | agreed on 31, not on 3 (of 34) |

- Same spot (same file, near line): 8. Together: 74 distinct repaired defects on 76 PRs (97 per 100, 77-122).
- The bootstrap interval is wider because catches cluster in some PRs. The README uses it.
- The intervals overlap. So this is no ranking. The two systems find mostly different defects.
- Repair-judge null control (defect text swapped to another PR): 0 false "repaired" of 223 (CP 0-1.6 %).
- Reviewer v3 cost: $3.89 per PR (about 0.2-0.4 % of a weekly limit per PR).
- Two "is this a real defect?" judges that saw only the code (no later change) failed their pre-registered check.
  See [NEGATIVE-RESULTS.md](NEGATIVE-RESULTS.md).

## 4. Bug attribution

| Set | Result | 95 % Wilson | Limit |
|---|---|---|---|
| Holdout: 33 past fixes with a developer-named culprit | 23 of 24 answers right (0.96); abstained on 9 | 0.80-0.99 | fixes older than the model cutoff (a memory probe recalled about 2 %); easier label type |
| Set 1 labels: 59 answer pairs (53 bug PRs), checked by Opus code reviewers | 45 of 59 right (0.76); judge path 36 of 40 | 0.64-0.85 | |
| Set 2 labels, variant without the fallback rule (pre-registered) | 22 of 25 right (0.88); 41 of 135 fixes answered | 0.70-0.96 | |
| Set 2 labels, variant with the fallback rule (used for set 2) | 25 of 30 right (0.83); 47 of 135 fixes answered | 0.66-0.93 | the fallback path alone: 3 of 5 |
| Judge path, set 1 and set 2 pooled | 58 of 65 (0.89) | 0.79-0.95 | |

- Set 2 labels: 1 more label was UNSURE and is not counted. If it is counted as wrong, the precision is 0.81
  (with the fallback rule) and 0.85 (without it).
- Set 2 = fixes merged 18-23 Oct 2026. Two Opus code reviewers per batch and an adjudicator checked the labels. They
  did not know which items were planted. They rejected 9 of 10 planted wrong labels.
- "Right" means "this PR wrote the faulty code". It does not mean "the defect existed at PR time".
- Baselines on the holdout: the git-blame method SZZ (Sliwerski-Zimmermann-Zeller) right in 7 of 16; an earlier
  single model judge right in 14 of 19.
- Earlier application to 45 automatic n8n bug labels (67 fixes): 27 agree, 4 traced to a different PR, 14 abstained.
  Cost $37.70. This does not show that the labels are often wrong.
- Method (attribution v3): [records/ATTRIBUTION-ROUND-v3.md](records/ATTRIBUTION-ROUND-v3.md). The attribution v4 attempt:
  [records/ATTRIBUTION-V4.md](records/ATTRIBUTION-V4.md)
  and [NEGATIVE-RESULTS.md](NEGATIVE-RESULTS.md).

## 5. Ceiling analysis of set-2 misses (internal triage, not a result)

Question: what did a reviewer need to see the bug at PR time? Items: the 11 set-2 bug PRs that v4 missed with no
matching idea. Two Opus graders per item (one neutral, one skeptical); an adjudicator on disagreement. Plan frozen by
hash before the run: [records/ceiling/PLAN.md](records/ceiling/PLAN.md).

| Category | Count |
|---|---|
| DIFF: visible in the PR diff alone | 0 |
| REPO: needs code in the repo outside the diff | 6 |
| LATER: needs knowledge that did not exist at PR time | 3 |
| LABEL_WRONG: the fix does not repair a defect of this PR | 2 |

Agreement of the two graders: 9 of 11. Cost $5.98. Limits: 11 items, one model family, low to medium grader
confidence. It points to repository context as the next lever. It is not a reviewer result.
The v6 check (section 6) tested one form of this lever, an explorer brief. It did not pass.

## 6. Reviewer v6 experiment (repo explorer): go/no-go check, NO-GO

Question: does a brief of repository facts carry what the set-2 REPO misses (section 5) needed? v6 = v4 plus one Opus
"repo explorer" agent before the idea agents. It has read-only tools (Read, Grep, Glob). For up to 6 changed symbols or
names, it collects callers, callees, contracts (types), tests, same-name uses and the other side of a
frontend/backend pair. Code checks every quote against the tree and adds the brief to the dossier. Design and review
adjudication: [records/DESIGN-L3V3.md](records/DESIGN-L3V3.md), [records/L3V3-ADJ.md](records/L3V3-ADJ.md).

| Step | Result |
|---|---|
| Smoke: explorer only, 2 seen set-1 PRs (no hit measured) | quotes that passed the code check 48 of 48 and 43 of 43; $1.30 and $0.95 per PR |
| Go/no-go: explorer only, the 6 set-2 REPO misses; one blind Opus judge per PR (fix diff + brief): "does the brief hold a fact that the fix needed?" | 0 "yes", 2 "partial", 4 "no" of 6 |
| Rule, frozen before the check (prompts, target rule and decision code hashed) | "yes" on fewer than 2 of 6 -> no A/B run |
| Decision | **NO-GO**. No A/B run on a fresh set. |
| Cost | $5.69 ($5.29 explorer, $0.40 judge), about 0.4 % of a weekly limit |

- Smoke: one PR was first VOID because of a code bug in the read-path scan. After the fix, the stored output passed.
- One crash fix during the check (a missing folder) is logged in the freeze file. It did not change prompts, briefs
  or the decision.
- Decision record: [records/GONOGO-L3V3.json](records/GONOGO-L3V3.json).
- Reading: the briefs did not carry the facts that these bugs needed. So, on these 6 PRs, a brief of callers,
  callees, types and tests of the changed code was not sufficient. This is one explorer run (up to 6 targets per PR)
  and one judge.
- The check is in-sample (6 seen PRs). It can stop a design. It cannot prove one. We did not tune the explorer after
  the check, because a tune on these 6 PRs would overfit.

## 7. Superseded: step 5 (17 October 2026)

These numbers came from older reviewers (reviewer v1, v2) on an older set. v3 and v4 replace them.
Run: 15 to 17 October 2026. Pre-registration: [records/STEP5-PREREG.md](records/STEP5-PREREG.md). Deviations:
[records/F2-DEVIATIONS.md](records/F2-DEVIATIONS.md).

Set: 23 bug PRs and 10 clean PRs. v1 = first multi-agent reviewer (mapper, 2 generators, lenses "contracts" and
"logic", refuters on the top 16). v2 = the same skeleton with improved prompts. Baseline = one agent, same model,
cost cap $7.5 per PR. One run per arm.

| Arm | Bug named in top 3, of 23 | 95 % Wilson | Clean PRs with an alert, of 10 | Mean $ per PR |
|---|---|---|---|---|
| v2 | 7 (30 %) | 16-51 % | 4 | 8.02 |
| v1 | 4 (17 %) | 7-37 % | 6 | 8.07 |
| Single agent | 3 (13 %) | 5-32 % | 1 | 0.58 |

- Paired differences (Newcombe method 10): v2 - v1 = +3 (-7.5 to +32.8 points); v2 - single agent = +4 (-0.8 to
  +35.7 points). Both intervals include 0.
- Before the refuter step, all candidates held the bug on 9 of 23 PRs (v1), 9 of 23 (v2), 4 of 23 (single agent).
- Judge null control: 0 "yes" of 44.
- Total cost about $550 (v1 $266, v2 $265, single agent $19; judge about $7).

## 8. Earlier, smaller measurements (superseded)

- Mutant screen: 12 merged PRs, each with one of its own hunks removed. v1 and v2 both had the removed hunk's defect
  among their candidates on 10 of 12. Synthetic; an upper bound.
- Slice check (12 PRs): v1 top 3 named 1 of 8 labelled bugs. Most misses did not exist at PR time. This finding led to
  the attribution system.
- Contamination note: a single-call baseline found 5 of 20 bugs on PRs before the training cutoff and 0 of 8 after
  it. This suggests model memory; it does not prove it.

## 9. Context: published results

Published benchmarks use other sets and other hit rules. The numbers are not comparable. We make no ranking claim.

| Source | Measure | Published number |
|---|---|---|
| c-CRAB (arXiv 2603.23448) | human review comments turned into tests | Claude Code 32 %; all tools together 41.5 % |
| SWR-Bench (arXiv 2509.01494) | best single run, recall / precision | 35.9 % / 14.7 % |
| SWE-PRBench (arXiv 2603.26130) | diff only, 8 models | 15-31 % |
| CRBugBench (arXiv 2610.13668) | recall at 5, post-merge bugs, open source | 36-64 %, by model |

## 10. Numbers that are not results

- The design notes hold two internal triage estimates: a "share of reachable bugs" and a gate-demotion estimate
  (see [NEGATIVE-RESULTS.md](NEGATIVE-RESULTS.md)). Both use seen data and model graders. They are not results.
- The step-5 numbers (section 7) were the headline of the first version of this repo. v3 and v4 replace them.
