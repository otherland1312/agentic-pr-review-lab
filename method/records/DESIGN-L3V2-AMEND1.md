# Reviewer v5 experiment: amendment 1 (2026-10-27)

Version names: v3, v4, v5 = reviewer versions (see [RESULTS.md](../RESULTS.md#version-names)). v4 is the current reviewer.
In this copy, only the version names, the title and this note were changed.

This file adds to DESIGN-L3V2.md. It does not change the running idea check or its frozen files.

## A1. Effort: back to 'high' (proposal)

Facts from the idea check (first 2 PRs; seen data, small n):
- Matched PRs: X (max + C2) 0, C (v4, high) 0.
- Effort max cost 1.45 x high. 3 of 18 X agents stopped at their budget. Ideas per PR: X 18.5, C 20.
- So max effort gave no more ideas and lost some agents to the budget stop.

Proposal:
- All P1 agents run at effort 'high' (as in v4). Generator caps per run as in v4 (Opus $1.6, Sonnet $0.8 nominal,
  $7 per run). usd_scale 1.0.
- K = 3 stays (evidence from the literature: SWR-Bench, CRBugBench). The check did not test K.
- C2 stays as designed. The check cannot split C2 from max effort. The fresh set reports the C2 size fields.
- Cost per PR at K = 3, high: generators 3 x $4.6 = $13.8, GAP about $0.6, provers about $7.4 (cap 48): about $22
  = 1.5 %W. Hard cap: CAP_PR = 21 + 1.6 + 10 = $32.6 = 2.2 %W. 15-20 PRs: about 22-29 %W.

## A2. Change C4: gate demotion

Problem (step 0 of the idea check; seen data): 4 of the 15 set-2 all-alert misses had a matching stored v4 idea. The
pipeline lost it after the idea stage: 2 at a gate, 1 never proved (PRE-HARNESS), 1 shown untested but not credited by
the judge.

Rule: an idea that a gate stops, or that no prover finished, is not dropped. It becomes an untested alert (tier U). Its
text says why it has no proof (for example "test mocks a changed module", "not proved: budget"). Tier U ranks below all
tested alerts. It counts in the all-alerts list (the PRIMARY measure). The shown top 3 keep the v4 order, so tested
alerts come first.

Demoted to tier U (the reason is a weak or missing test, not evidence against the idea):
- GATE reasons about the test's quality: the test mocks a changed module, spy-replaces a changed symbol, or stubs a
  changed component; the test does not call changed code.
- GATE reasons about the citation: contract quote not found at the cited place, quote too short, quote not in pr.md.
- No finished proof: PRE-HARNESS, SETUP (also after the Opus retry and the tracer), OPEN-BUDGET, INFRA, and ideas
  over the prover cap (v5 OVER-PROVER-CAP).
- If one idea has several gate reasons, it is demoted only when ALL reasons are in this list.

Hard drops (unchanged; the reason is evidence against the idea, a product rule, or a duplicate):
- Evidence against: TESTED-PASS and NOT-REPRODUCED (the test ran and the PR tree behaved correctly); GATE "a PR test
  line asserts the /repo value" (the PR's own test wants this value); INTENT blocks (pr.md states this outcome);
  TRACE-INVALID (the tracer quotes failed the code check).
- Product rule: IMPACT-HIDDEN (dev-tooling, text-only), the impact rule (final_impact must be in SHOW_IMPACT).
- Duplicates: MERGED-SHOWN, GROUPED (same line), and a demoted idea on the same file and line as an existing alert
  (v3 same_root, line cap 2 per line).

Why general: a gate checks the test, not the idea. A weak test is no proof for the idea, and no proof against it. The
rule names gate classes, not the 2 seen items.

Cost: $0 (no agent). Code: l3v2 show() wrapper, after the v4 show, before the cap.

## A3. Offline estimate on stored data ($0; SEEN DATA, NOT A CLAIM)

Script: c4est.py, a scratch script (not included) (reads p2, p3, p5 and alert files of newset-run/ and newset2-run-v1/, and the step-0 judge
of ideacheck-v2/; nothing written). Dedup: same file and line (upper bound); with +-3 lines in brackets.

| | set 1 (v3, 53 PRs; 39 in the denominator) | set 2 (v4, 24 PRs) |
|---|---|---|
| all alerts per PR now | 6.81 (39: 7.15) | 8.25 |
| extra tier-U alerts per PR | +2.04 (+1.77) (39: +2.08) | +3.29 (+2.50) |
| PRs with an extra alert | 42 of 53 | 22 of 24 |
| extra alerts in a top-3 slot (PRs with < 3 alerts) | 7 on 6 PRs | 1 on 1 PR |
| all-alert misses with a matching stored idea | 3 (of the 39) | 4 of 15 |
| of these, C4 makes the matched idea an alert | 1 (PRE-HARNESS) | 3 (mock gate, quote gate, PRE-HARNESS) |

- Set 2: all-alerts hits would go from 9 to 12 of 24, if the judge grades the demoted alert as it graded the idea.
  The 4th PR (shown untested, not credited) does not change.
- Set 1: the other 2 matched ideas stay hard drops ("a PR test line asserts the /repo value"; "test does not call
  changed code" plus an INTENT block). This shows that the hard-drop list also loses hits.
- Noise cost: about +2 to +3.3 alerts per PR in the all-alerts list (+30 to +40 %). The shown top 3 change on few PRs
  (set 1: 6 PRs; set 2: 1 PR), because tested alerts rank first. None of the 4 gains is in a top-3 slot.
- Limits: seen data. The step-0 judge graded ideas, not tier-U alert texts. Set 1 numbers use v3 (not v4) outputs.
  The rule was written after the step-0 facts. Only the third fresh set can show the effect.

## A4. Open risks

- Tier U adds noise to the all-alerts list. The all-alerts number becomes less strict, so report the all-alerts hits
  with and without tier U (code can split them at $0).
- A demoted idea with a mocked test can be a false alarm that the gate correctly stopped. The hit rule cannot see this.
  The h2h catch data (author fixed it before merge) can measure the false-alarm side at $0 later.
- Effort 'high' at K = 3 is not tested as a whole either. The fresh set gives the only real number.

## Idea-check result (2026-10-27 12:59, frozen rule, seen PRs)
- 4 of 6 planned PRs complete (cap $88 reached at $75.24 + reserve; first run lost 4 PRs to the disk guard, flags cleared, see ideacheck-v2/DISK-RESET-NOTE.json).
- Matched PRs: X (v5, K=1, effort max + C2) 0 of 4; C (fresh v4 run) 0 of 4. Null "yes": 0 on both arms.
- Decision by the frozen rule: FAIL (X <= C). No fresh run of this X configuration.
- X: $10.61 per PR, 7 of 36 agents stopped at budget, 18.0 ideas per PR. C: $6.81 per PR, 3 stopped, 20.0 ideas.
- Reading: on PRs where v4 had no matching idea, 8 fresh draws (4 per arm) gave 0 matches. Re-sampling, effort max and
  the curated context show no sign of reaching these bugs. Full report: idea-check/REPORT.json.
