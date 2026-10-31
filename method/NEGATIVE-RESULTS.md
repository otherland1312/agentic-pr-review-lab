# Negative results

Status: 30 October 2026. This file lists the things that did not work. All judges and graders are Opus models.
Names: see [RESULTS.md](RESULTS.md#version-names). v3 = reviewer v3 (test-backed). v4 = reviewer v4, the current
reviewer. v5 and v6 = two proposed next reviewer versions that failed their checks (sections 2 and 3).

## 1. The reviewer v3 design overfit: 65 % to 28 %

- On its design PRs, v3 found the later-fixed bug in 15 of 23 PRs (65 %).
- On set 1 (39 fresh bug PRs, never used for design), it found 11 of 39 (28 %, CP 95 % 15-45 %).
- So the design-set number was too high. We report 28 % as the estimate. Each new version now gets a new, unseen set.
- v4 then found 9 of 24 (38 %, 19-59 %) on set 2. The difference to v3 is within noise. So v4 does not show
  that the overfit was repaired.

## 2. Reviewer v5 experiment, idea check: FAIL (0 of 4 against 0 of 4)

v5 tried to get more bug ideas. The check arm X used one idea run with effort "max" and a code-computed caller and
callee context (small windows of code around changed exported symbols). The control arm C was a fresh v4 idea run
(effort "high"). Design: [records/DESIGN-L3V2.md](records/DESIGN-L3V2.md), [records/DESIGN-L3V2-AMEND1.md](records/DESIGN-L3V2-AMEND1.md).

- Items: set-2 PRs where the stored v4 run had no matching idea. Pool: 15 all-alert misses; 4 of them had a matching
  stored idea; 11 had none. A seeded sample of 6 was drawn from the 11. 4 PRs completed before the cost cap.
- The later ceiling analysis (section 5 of RESULTS.md) graded 1 of these 4 PRs as LABEL_WRONG.
- Rule, frozen before the run: PASS needs X >= 2 matched PRs AND X > C AND no null "yes" on X. FAIL if X <= C.

| Arm | Matched PRs | Null "yes" | $ per PR | Agents stopped at their budget | Ideas per PR |
|---|---|---|---|---|---|
| X (effort max + caller and callee context) | 0 of 4 | 0 | 10.61 | 7 of 38 | 18.0 |
| C (fresh v4 run) | 0 of 4 | 0 | 6.81 | 3 of 38 | 20.0 |

- Decision by the frozen rule: FAIL. No fresh-set run of v5. Total spend $75.24.
- Effort max cost 1.48 times effort high and gave no more ideas.
- Reading: on these PRs, 8 fresh idea runs gave 0 matches. More effort and re-sampling did not reach these bugs.
- These are seen PRs, and the sample is small. The check can stop a design. It cannot prove one.

Follow-up (internal triage, not a result): two Opus graders sorted the 11 set-2 misses without a matching idea.
None was visible from the diff alone. 6 needed code outside the diff. 3 needed knowledge that did not exist at PR
time. 2 had a wrong label. Details: [RESULTS.md](RESULTS.md), section 5.

## 3. Reviewer v6 experiment (repo explorer): NO-GO (0 of 6)

v6 tried to give the idea agents facts from outside the diff. The ceiling analysis had sorted 6 set-2 misses as "needs
code outside the diff". v6 = v4 plus one Opus "repo explorer" agent with read-only tools. It writes a short brief per
changed symbol: callers, callees, types, tests, same-name uses, frontend/backend pair. Code checks each quote.
Design: [records/DESIGN-L3V3.md](records/DESIGN-L3V3.md).

- Smoke on 2 seen set-1 PRs: the format worked. All quotes passed the code check. Cost about $1 per PR.
- Go/no-go on the 6 set-2 REPO misses, frozen before the check: a blind Opus judge saw the fix diff and the brief.
  Rule: "yes" on fewer than 2 of 6 -> no A/B run.
- Result: 0 "yes", 2 "partial", 4 "no" of 6. Decision: NO-GO. No A/B run. Cost $5.69 (about 0.4 % of a weekly limit).
- Limits: 6 PRs, in-sample, one explorer run, one model judge. Record: [records/GONOGO-L3V3.json](records/GONOGO-L3V3.json).
- Reading and details: [RESULTS.md](RESULTS.md), section 6.

## 4. Attribution v4 experiment (defect gate and verifier): stopped after its pre-check

Goal: attribution v4 should answer more fixes than attribution v3 at about the same precision. Attribution v4
added a defect gate ("is this a real bug fix?") and a verifier that checks if the faulty code already existed
before the picked PR.

- A pre-check on the development and holdout fixes came first. The targets for it were registered before it ran.
- The verifier was safe, but it accepted too few right picks. A fresh-set run would give far fewer new answers than
  the registered minimum. So we stopped. No fresh-set run of attribution v4.
- The analysis showed that most abstentions of attribution v3 are correct: the culprit is older than the search
  window, there is no culprit, or the fix is not a bug fix.
- Attribution v3 stays the attributor. Numbers and design: [records/ATTRIBUTION-V4.md](records/ATTRIBUTION-V4.md) (sections 2 and 9).

## 5. Two "is this a real defect?" judges failed their check

In the head-to-head (76 merged PRs), we first wanted a judge that decides from the code alone if a comment names a
real defect. Such a judge could also count defects that the author did not repair.

- Calibration: 20 PRs with 36 known real catches (the author repaired them before merge). The pre-registered gate
  needed at least 24 "yes" of 36.
- One judge said "yes" on 8 of 36. The other judge said "yes" on 14 of 36. Both failed.
- So we report neither judge. We used the repair rule instead: the author later changed the lines, and a judge says
  that the change repaired the named defect.

## 6. Gate demotion: a gain in the metric only

Proposal (v5 amendment, change C4): an idea that a test gate stopped, or that no prover finished, becomes an untested
alert in the all-alerts list. It is no longer dropped.

- Facts on set 2 (seen data): 4 of the 15 all-alert misses had a matching stored v4 idea. The pipeline lost these
  ideas after the idea stage.
- An estimate on stored data showed more hits in the all-alerts list. But none of the gained hits would be in a
  shown top-3 slot, and each PR would get more untested alerts.
- So the gain is in the primary metric (all alerts), not in what a developer sees. The rule was written after the
  data was seen. We do not report this estimate as a result.

## 7. Smaller points

- The top-3 cap of v4 loses 4 of the 9 all-alert hits on set 2. The ranking features are weak.
- A "share of reachable bugs" number in the internal notes uses seen data and model graders. It is not a result.
