# Reviewer v4 design: bug-class spread, INTENT and UI-TEXT lenses, top-3 cap

Version names (see [RESULTS.md](../RESULTS.md#version-names)): v3 = reviewer v3, the test-backed reviewer (code name l3).
v4 = reviewer v4, the current reviewer (code name l3.1; files `*l3v1*`).
In this copy, only the version names, the title and this note were changed.

Date 2026-10-26 (review fixes applied the same day). v4 is v3 plus 4 changes. The changes are in new files only. v3
files are frozen and stay the same. The fresh set (24 bug PRs) was not opened. Design data: newset-run/ (39 bugs),
h2h-run/ (76 merged PRs), cubic counts, and only the status and verdict fields of the v3 units in the h2h catch data.
Two reviewers checked the first draft: "go after fixes". This version has their 10 fixes.

## Problem (measured)

- Recall 11 of 39. In 25 of 28 misses, no idea named the bug (review/NEWSET-PATTERNS-FAIL-A.md, -FAIL-B.md).
- Noise: 4.4 comments per PR on h2h; 14 % of them were later repaired by the author.
- The prover is not the main loss. Almost every idea reproduces (newset: 323 tier-1 alerts on 53 PRs). The idea choice
  and the output volume are the problems.

## Pre-registered decision rule (fix 10)

- PRIMARY: hits on ALL alerts (tag newsetall: alerts-all.json, before the C4 cap). Report k of n (n = 24) with the
  Clopper-Pearson 95 % interval.
- SECONDARY: hits on the shown top 3 (tag newset), and comments per PR.
- Both use the frozen judge (judge_l3.py, judge_step5.py) and the frozen hit rule (grade 2 = hit).
- Noise: the v3 rate 11/39 = 28 % gives about 7 of 24. Clopper-Pearson for n = 24: 5 -> 7-42 %, 7 -> 13-51 %,
  9 -> 19-59 %. A difference of about 2 hits from the v3 rate is inside noise. Only a large change (for example 11 or
  more of 24, or 3 or fewer) is a clear signal.

## Change C1: spread rule (bug classes and charters)

- What: each idea names 1 of 10 bug classes. If one agent writes a second idea in the same class, code keeps it with
  class_repeat = True. In P2 code puts these repeats after all other ideas, so they get a prover only if the budget
  has room (fix 3; nothing is dropped). Code gives each generator one charter class per PR. The generator checks that
  class and writes an idea in it ONLY if it finds a defect; else it writes a charter_note (fix 2; no forced idea).
  Natural pairs first (for example READERS -> CONTRACT), then the free classes, so each class has an owner. The GAP wave
  gets the class list only: no spread rule and no "most visible theme" text (fix 3).
- Classes (fix 4, verbatim from L3V1-CLEAN-TEXT.md): INPUT-EDGE, REPEAT-LIFECYCLE, CONCURRENCY, ERROR-PATH, ACCESS,
  CONTRACT, CONFIG-ENV, STORED-DATA, UI-RENDER, USER-TEXT. UI classes are charters only for PRs with UI files.
- Bug class: idea collapse. Parallel reviewers with the same input pick the same hot theme. The other classes get no slot.
- Why general: it is a property of the review method (many agents, few slots), not of a code area.
- Data: idea clusters in 12 of 23 analysed misses (FAIL-A pattern 4, FAIL-B pattern 5).
- Expected effect: more distinct ideas per PR. Main target: misses that code reading can find.
- Cost per PR: no extra agent; longer prompts. Summary field: UNSET class count and repeat count per agent (fix 3).
- Overfit check: the class texts came from an agent with no access to the data (fix 4). Lint in tests_l3v1.

## Change C2: lens INTENT (stated job versus behaviour)

- What: a new Opus lens. Text verbatim from L3V1-CLEAN-TEXT.md: write down the job from the PR text and tests, check
  every path that must do it, compare with existing code that does a similar job, check access in two directions, check
  that the PR tests prove the job. Code skips this lens when pr.md has no body (fewer than 5 words besides headings) AND
  the PR adds no tests (fix 7). On design data the skip never happened (125 PRs).
- Bug class: the PR's own tests pass, but the code does less than, or other than, the stated job.
- Why general: every PR states a job. "Job done on one path only" and "one direction checked" are general review errors.
- Data: intent pattern in 6 of 12 (FAIL-A) and 2 of 11 (FAIL-B); direction pattern in 2 + 2.
- Cost per PR: +1 Opus generator (stored mean Opus generator spend $0.62).
- Overfit check: written without data access. The intent gate (INTENT_SYS) is unchanged.

## Change C3: lens UI-TEXT and a component-test path

- What: a new Opus lens on PRs that change UI files. Text verbatim from L3V1-CLEAN-TEXT.md. UI files = .vue, .tsx,
  .jsx, style files and locale data files. Stores and composables (.ts) are NOT UI files; the v3 FE-STATE lens covers
  them (fix 7). Code gives the UI files to the lens as PRIMARY FILES; an idea of this lens on another file is dropped
  (fix 7). Prover addendum: write a component test with the package's own render helper; render the REAL changed
  components; assert what the user sees; for text, compare with a code value or behaviour and quote it (file:line).
- Gate rules (fix 6):
  - D5 extension: a test that stubs a changed component ("stubs:" object or list, by name or kebab-case name), or a
    shallow render when the PR changes 2 or more components, fails the gate.
  - A test whose contract source is "sibling" (only another element elsewhere) ranks at most as tier 2 (SHOWN-U level).
  - A new_feature test of a UI-RENDER or USER-TEXT idea ranks as tier 2 in the cap.
  - A USER-TEXT idea in a locale data file leaves "text-only" only if its test passed D5 and its contract is a code
    value or behaviour with a /repo or /base file:line quote (not pr.md, not a sibling).
- Bug class: user-visible defects (render, state, controls, focus, layout, false or missing text).
- Why general: any frontend PR can have these defects; the method is a general UI review checklist.
- Data: UI or copy defects in 4 of 12 (FAIL-A) and 6 of 11 (FAIL-B) misses. Frontend tests already replay in the
  harness (newset: 176 frontend tests reproduced and passed the gate).
- Cost per PR: +1 Opus generator on PRs with UI files (28 of 53 newset PRs).
- Overfit check: written without data access; lint.

## Change C4: output cap (same-root merge only)

- What: after the v3 show rule, two alerts merge into one comment only when v3 same_root says so (same file, line +-3,
  and the same failure line when both have tests; v3 R2a/V2 behaviour, fix 8). The merged idea sentence is added as
  "Also at this spot". Rank: tier (with the C3 rules), then support (MERGED-SHOWN ideas within +-3 lines, max 3), then v3
  order. Keep the top 3. alerts-all.json keeps all alerts before C4, with no merge text.
- Fact: the v3 show rule already merges same_root pairs. So on all stored h2h and newset outputs the C4 merge merged
  0 alerts. C4 is in practice a ranked top-3 cap.
- Bug class: noise (many weak comments per PR). Why general: a fixed comment budget is a product rule for any reviewer.
- Cost per PR: $0.

### Offline cap check ($0)

Rule features exist before the judge: state tier, prover kind, model, impact, code score, roles, support, position.
Label: "author repaired it before merge" (h2h catch judge, final CAUGHT). 332 v3 alerts on 76 PRs, 56 CAUGHT,
48 caught spots (same file +-5 lines), 25 PRs with a catch. Single-feature repaired rates: tier 1 18 %, tier 2 10 %.
Code score did not help (score 50+: 1 of 31). The ranking has little power; the cap mainly cuts volume.

| Rule (h2h, 76 PRs) | comments / PR | caught spots kept (of 48) | PRs with catch (of 25) |
|---|---|---|---|
| v3 today | 4.37 | 48 | 25 |
| v3 order, top 2 | 1.49 | 21 | 17 |
| v3 order, top 3 | 2.14 | 24 | 18 |
| first draft: +-5 spot merge + tier/support, top 3 | 1.97 | 31 | 22 |
| **final: same-root merge + tier/support, top 3** | **2.14** | **26** | **19** |

The first draft merged by file +-5 lines. That window is the window of the catch metric, so part of its gain came from
the metric unit. Fix 8 removed it. Effect of the final rule on the 39 newset bugs (stored judge finding_index, 0-based):
comments per bug PR 7.15 -> 2.85; hits kept 7 of 11 (lost: 36280, 38989, 40407, 41031); partials kept 4 of 5. With
fewer comments the judge can match another comment, so this is an estimate. For this reason the PRIMARY number is
the all-alerts number.

## Measurement (fix 1)

- fresh_run_v1.py: tag newsetall in TAGS. `all-make` (copy of newset_run.diag_make) writes out-l3-newsetall/<pr>/
  alerts.json from alerts-all.json, with no "Also at this spot" text, and a summary.json. `judge --tag newsetall --go`
  and `judge --tag newset --go` run the frozen judge on both tags.
- `report-v1` ($0) writes newset2-run-v1/report-v1.json: all-alerts hits (PRIMARY, Clopper-Pearson); top-3 hits as
  judged (with the merge text); top-3 hits from the all-alerts judge at $0 (hit alert = a shown alert, or merged into a
  shown alert via merged_iids); merged_iids per PR; comments per PR; loss buckets (CAPPED, SPOT-MERGED) for all-alerts
  hits that the top 3 lost. `report` adds CAPPED and SPOT-MERGED buckets to the frozen analysis (in memory only).

## Not changed

Dossier, provers (except the prompt addendum), intent check, tracer, pair check, judge, hit rule, analysis code.

## Cost (fix 5)

- Budgets: CAP_PR $10 -> $13; generator phase $5 -> $7; prover share $5 -> $6.
- Prover room per idea (newset means: generators $3.72, 16.1 ideas; v4 has about 1.21 x generators and ideas):
  v3 $0.32; v4 $0.37. The PR with the most ideas: v3 $0.17, v4 $0.21. So the room is at least as in v3.
- Summary field n_open_budget per PR shows if the budget cut ideas.
- Estimate per PR: v3 $6.17 -> v4 about $7.5 (generators about $4.5, provers and checks about $2.8). Max $13.
- Total: 24 PRs about $180, two judge passes about $3 each, null control about $2.4: about $190. NS_TOTAL_CAP $340.
- Weekly limit (newset rate: $240.6 = 14.2-16.0 %): about 0.45-0.5 % per PR (max 0.8 %); the full run about 11-13 %.

## Expected effect (honest range)

- C1-C3 target about 15 of the 25 no-idea misses. A realistic gain is +2 to +5 hits per 39 on all alerts. On n = 24,
  this is near the noise limit (see the decision rule).
- The top-3 cap loses about 1 hit in 3 on newset (7 of 11 kept). The sure gain is less noise: about 2 to 3 comments per
  PR instead of 4.4 (h2h) or 7.2 (newset bug PRs).

## Files (new; no frozen file changed)

- L3V1-CLEAN-TEXT.md: the classes and the two lens texts. An agent with no access to the data wrote them.
- prompts_l3v1.py: classes and lens texts (verbatim copy, test-checked), spread and charter texts, prover UI addendum;
  all other texts from prompts_l3.
- l3v1.py: "import l3v1" switches l3_run in memory (prompts, jobs, spread rule, P2 order, stub gate, impact rule, tiers,
  cap, budgets, summary fields). `python3 l3v1.py plan` gives the $0 job plan from stored design data.
- fresh_run_v1.py: copy of fresh_run.py for v4; run dir newset2-run-v1/ (not created yet); same seed and removal list
  as the v3 fresh run; tags newset and newsetall; all-make, report-v1; the freeze hashes the v3 + v4 files.
- tests_l3v1.py: 20 tests.

## Checks run ($0)

- tests_l3.py: 25 passed. tests_l3v1.py: 20 passed (clean text verbatim, switch, frozen hashes, charters, jobs and
  prompts, intent skip rule, UI file rule, spread rule keeps repeats and skips GAP, P2 order, stub gate, text contract,
  tier rules, same-root merge and cap, uncapped list, summary fields, overfit lint with the reviewer phrases, fresh
  runner config, report-v1 and loss buckets, real stage_p1 with fake agents, replay of stored h2h outputs).
- sha256 of l3_run.py, prompts_l3.py, l3_prove.py, l3_dossier.py, judge_l3.py, newset_run.py, fresh_run.py, tests_l3.py,
  l3_audit.py: same before and after.

## Overfit check per change

- C1: classes from the clean text (no data access); lint over all new texts (no numbers of 4+ digits, no file names,
  54 seen-fix tokens and reviewer phrases).
- C2: lens text from the clean text; the skip rule uses only the PR body and PR tests.
- C3: lens text from the clean text; the gate rules name no component or library.
- C4: 2 parameters (support window 3 = v3 same_root, k = 3); merge = the v3 rule. The newset effect did not choose it.

## Open risks

- The cap costs hits (4 of 11 on newset). The ranking features are weak. The primary number avoids this risk.
- UI and text tests can still assert the prover's own view. The tier and text-contract rules limit the effect.
- The stub check uses names. A stub that a helper adds hides from it.
- One run per PR; run-to-run spread is unknown.
