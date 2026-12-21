# l3.4 design (reviewer v7): K = 3 idea runs + agreement ranking

Date 2026-10-31. Status: design only. No code and no model call for this document. Reviewed (review/L3V4-PRIMED.md,
review/L3V4-UNPRIMED.md) and adjudicated (review/L3V4-ADJ.md). Section 13 has the changes. Where a section below
differs from section 13, section 13 applies.
l3.4 = frozen l3.1 (reviewer v4) + TWO changes (C1, C2). All other parts stay as in l3.1: effort high, the same models,
the same prompt texts, gates, provers, tracer, intent check, pair check, judge and hit rule.

Names used here:
- v4 = l3.1 (l3v1.py, prompts_l3v1.py). v5 = l3.2 (DESIGN-L3V2.md). v6 = l3.3 (DESIGN-L3V3.md). v7 = l3.4 (this file).
- idea run: one pass of all P1 idea generators of v4 (GEN or GEN-s<k>, READERS, TEST-FIRST, DELETED, the lenses L-*).
  The GAP wave is not part of an idea run.
- same_root: the l3 function l3_run.same_root (same file and line +-3; for nearby lines the same failure line of the
  replay tests is necessary).
- group: the ideas on the same file and the same line (l3v2.group_ideas = same_root without test signatures).
- test-backed: an alert of tier SHOWN-T (a replay test fails on the PR tree and passes on the base tree, and the gates
  pass). This is tier rank 0 in l3v1.tier_rank.
- %W: percent of the weekly subscription limit. 1 %W is about $15.
- hit: the frozen judge (judge_l3 -> judge_step5) gives grade 2 to an alert for the later fix of the PR.

## 1. Why (measured facts)

- v4 on set 2 (24 PRs): 9 of 24 hits on all alerts, 6 of 24 on the shown top 3 (newset2-run-v1/report-v1.json). All 4
  lost hits were lost at the cap of 3 ("capped").
- The main loss is "no matching idea" (DESIGN-L3V2.md section 1).
- v5: K = 3 was designed but never tested. Only K = 1 at effort max ran (idea check, 4 seen PRs): 0 matched PRs in both
  arms. Effort max cost 1.45-1.6 x high, and 7 of 36 agents stopped at their budget. Effort max is not part of v7.
- v6 (explorer brief) ended at NO-GO. It is not part of v7.
- Literature (../FRONTIER-2026-10-27.md): repeated independent runs + merge is the technique with the strongest
  evidence (SWR-Bench recall 13.9 -> 30.4 % with 10 runs; CRBugBench +4.7 points with 5 runs). Agreement across runs
  as a rank signal is industry practice (self-reported, not measured by a paper).
- Evidence against C1 (honest): in the v5 idea check, 8 fresh idea draws (4 PRs x 2 arms) on PRs that v4 missed found
  0 matching ideas. So more draws may not reach the hard misses. The gain of C1 can come mostly from bugs that one v4
  run finds only sometimes.

Run-to-run noise of idea runs ($0, measured for this design on stored data; seen PRs, file and line fields only):
- Data: the 4 idea-check PRs, three independent idea runs each: stored v4 run (set 2), fresh v4 run (arm C of the idea
  check), fresh v5 K = 1 run (arm X; effort max + caller context, so not a pure v4 run). GAP ideas left out.
- One run: 17-24 ideas on 9-15 distinct lines (mean 12.4 lines).
- Two v4 runs: 33-83 % of the ideas of one run are on a line that the other run also has (mean about 55 %).
- Three runs: 54.3 raw ideas and 24.5 groups (distinct lines) per PR, about 2 x the lines of one run. Of all groups,
  69 % come from 1 run only, 15 % from 2 runs, 16 % from 3 runs.
- Reading: the idea runs are noisy. A second and a third run add many new places. This is the mechanism of C1. It also
  means that a single fresh v4 run is a noisy measure (section 7.8).

## 2. What changes against v4

| Item | v4 (arm A) | v7 (arm B) |
|---|---|---|
| P0 dossier, jobs, lenses, charters | v4 | the same |
| P1 idea runs | 1 | K = 3 (run 1 = v4 text; runs 2, 3 seeded) |
| GAP wave | once, after run 1 | once, after all 3 runs |
| P2 | exact merge, all ideas to the provers | exact merge, then same-line groups and prover passes (l3v2 code) |
| prover cap | none (budget only) | 48 provers per PR and the $ budget (section 3.4) |
| shown top 3 order | tier, support, position | test-backed, run agreement, tier, code score, position (C2) |
| all alerts (alerts-all.json) | all alerts | all alerts (no change of the rule) |
| effort, models, prompt texts, gates, provers, judge | v4 | the same |

## 3. Change C1: K = 3 independent idea runs

### 3.1 Runs and seeds

- Run 1: the v4 jobs with the v4 prompt texts, byte for byte. Same role names, same budgets, same effort. Thus run 1 is
  a normal v4 idea run.
- Runs 2 and 3: the same jobs with the role suffix ".r2" and ".r3". The seed of run k is code ($0):
  (a) a "FILE ORDER (run k)" line with the changed reviewable files in a seeded random order
  (seed sha256("<pr>|r<k>"), max 40 files, no *.ee.* file); this also changes the read order inside a slice;
  (b) the charter classes rotate by k-1 places in the class order, so each generator of run k checks another class first.
- Nothing else differs: no new rule text, the same lenses, the same slices (the slice file sets come from the dossier
  and stay the same), the same models.
- The seeds re-use l3v2.expand_jobs and prompts_l3v2.ORDER_TEXT (built and tested for v5, never run at K = 3).
- Why seeds and not only re-sampling: the models already sample with variation, but the v4 runs share the same file
  order and charters. The seeds make the runs less correlated at $0. The rotation re-uses the v4 charter texts.

### 3.2 GAP wave

GAP runs one time, after all 3 runs, on the changed decision points that no idea of any run covers (frozen l3 rule).
With 3 runs fewer points stay uncovered, so GAP costs less than in v4 or does not run.

### 3.3 Merge by root cause (existing logic only)

- P2 step 1: the frozen l3 exact merge (same file, line and trigger text).
- P2 step 2: l3v2.group_ideas: ideas on the same file and line form one group (same_root without signatures).
- After the provers: the frozen show() merges nearby-line alerts with same_root and the test signatures
  (MERGED-SHOWN), and l3v1.cap_alerts merges same-root alerts (SPOT-MERGED). No new merge rule.
- Group fields: members, runs (the set of runs 1, 2, 3 that have a member; GAP adds no run), agreement = len(runs).

### 3.4 Provers: union or not, and the cap

Options (estimates from the 4-PR noise data, section 1; v4 cost of P3-P5 = $0.156 per proved idea, set 2):

| Option | Provers per PR | P3-P5 cost per PR | Risk |
|---|---|---|---|
| O1 prove the full union (all raw ideas) | about 54 | about $8.5 | pays for paraphrases on the same line |
| O2 pass 1 (one per group) + pass 2 (max one more member per group, from another agent and with another trigger) | about 34 (max 40 on the 4 PRs) | about $5.3 | a third distinct idea on one line is not proved |
| O3 pass 1 only | about 24.5 | about $3.8 | loses the second distinct idea on a line, which v4 proves |

Decision: O2 (l3v2.order_ideas, unchanged) for the ideas that run 1 does not have. ADJ: before O2 comes pass 0 =
all ideas with a run-1 member, in the P2 order of arm A, never cut (section 13, A2). Reasons: O3 can lose ideas that v4 proves, so it can make B worse than A
by construction. O1 adds about $3.2 per PR mostly for same-line repeats. O2 proves every place and 2 distinct ideas
per place.
- Prover order: pass 1 first, then pass 2; inside a pass: GAP-only last, class_repeat last, agreement high first, code
  score high first (l3v2 rule, unchanged).
- Count cap: MAX_PROVERS_PR = 48 (l3v2 value, unchanged). On the 4 PRs, O2 needs 27-40 provers, so the cap seldom
  stops a prover. Ideas over the cap get state OVER-PROVER-CAP; the rest of each group gets state GROUPED. They are
  not proved and they are not alerts (as in v5). They count for agreement.
- Dollar cap: the prover share inside CAP_PR is $10 (l3v2 prover_share). The frozen l3 reservation rule stops provers
  when the PR cap is reached (OPEN-BUDGET). Worst case: 48 provers x $0.156 = $7.5 plus in-flight reservations, so $10
  is enough for O2.

### 3.5 Budgets (code constants; l3v2.configure)

configure(k=3, effort='high', c2=False, v2_p2=True, run_gen_cap=7.0, usd_scale=1.0, prover_share=10.0):
- Generator caps per agent as v4 (Opus $1.6, Opus slice $1.2, Sonnet $0.8 nominal). GEN_PHASE_CAP = 3 x $7 = $21.
  gen_budgets() scales by the same factor as v4, so each run-1 agent gets the same budget as in v4.
- GAP $1.6. CAP_PR = 21 + 1.6 + 10 = $32.6 per PR (hard cap; v4: $13).
- PR wall limit 4 h (unchanged). v4 mean wall time 38 min. P1 of v7 has 3 x about 8 agents under the global limit of 8
  agents, so P1 takes about 3 x longer. Expected wall time about 70-90 min.

## 4. Change C2: top-3 order by test, agreement, code score

- Shown order (new key, ascending; ADJ A5: the full tier comes first):
  1. the l3v1 tier rank (unchanged from v4);
  2. run agreement, high first (number of the K runs that produced the same root cause, 0-3);
  3. the l3 code score of the alert's idea, high first (note: its role term also counts cross-run exact merges);
  4. position in the frozen show() order.
- Run agreement of an alert = the number of distinct runs over: the P2 group of the alert's idea (also GROUPED and
  OVER-PROVER-CAP members), the ideas that show() merged into the alert (MERGED-SHOWN, the same same_root call), and
  the alerts merged at the cap step (SPOT-MERGED). GAP ideas add no run. A GAP-only alert has agreement 0.
- The l3v1 "support" count is not in the key: its members are inside the agreement count.
- Only the order changes. The cap (3), the same-root merge at the cap, the "Also at this spot" text and the tier rules
  stay as in l3v1.cap_alerts.
- alerts-all.json (all alerts before the cap) does not change. It stays available for the all-alerts metric.
- $0 extra files: alerts-v4order.json (the top 3 of B by the v4 key) and, for arm A, alerts-v7order.json (the top 3 of
  A by the new key; agreement is 1 for all non-GAP alerts, so the key is test-backed, tier, score). These let the
  report split the effect of C1 and C2 at $0 (report only).
- Note: in the v5 $0 replay on set 2 (one run, agreement = roles), agreement-first kept 4 of 9 hits and the v4 order 5
  of 9. With one run, agreement was not better. C2 uses agreement across runs, which that replay could not test.

## 5. Why both changes are general (overfit check)

| Change | Why it is general |
|---|---|
| C1 K = 3 runs | Repeated sampling and merge works for any model and any repository (papers, not our data). K = 3 is the v5 choice from the literature. The seed is a hash. No new rule text, no bug class, no file, no PR. |
| C1 seeds | File order and charter rotation re-use v4 texts. They name no defect. |
| C1 prover policy O2 | Chosen from cost and from "do not prove less than v4". Group size counts only; no bug text was read. |
| C2 test-backed first | A replay test is evidence of any defect kind. This rule is already the first key of v4. |
| C2 agreement | Self-consistency: a defect that independent runs find again is more likely real. This holds for any code base. |
| C2 code score | The existing l3 score (dossier signals), unchanged. |

Data used for this design: counts, costs, file and line fields of stored ideas (4 seen PRs), the l3, l3.1 and l3.2
code and prompts. No bug text, no fix text, no judge reason. The key order of C2 comes from the owner spec, not from a
data look. No prompt text is new. The review panel repeats the overfit check.

## 6. Cost per PR

Data: v4 on set 2: $8.27 per PR = generators $4.60 + GAP $0.60 + P3-P5 $3.07 ($0.156 per proved idea, 19.75 ideas).
A fresh v4 idea run in the idea check cost $5.72 for the generators. So one run costs $4.6-5.7.

| Item | v4 | v7 (expected) | v7 range |
|---|---|---|---|
| generators | $4.60 | 3 x $4.60 = $13.80 | $13.8-17.2 |
| GAP | $0.60 | about $0.5 | $0-1.6 |
| provers, retries, intent, tracer, pair check | $3.07 | 34 x $0.156 = about $5.3 | $4.2-7.5 |
| total per PR | $8.27 = 0.55 %W | about $19.6 = 1.3 %W | $18-26 = 1.2-1.7 %W |
| hard cap per PR (CAP_PR) | $13 = 0.87 %W | $32.6 = 2.2 %W | |
| judge (all alerts + null) | about $0.14 | about $0.25 (about 1.7 x alerts) | |

v7 costs about 2.4 x v4 per PR. Owner rule: cost does not decide; bugs found decides. The hard cap bounds it.

Cost of the A/B run (section 7; B re-uses run 1 of A, so B pays only runs 2 and 3, GAP and its provers):
- per PR: A $8.4 + B about $15.0 + judge about $0.4 = about $23.8 = 1.6 %W.
- n = 25: about $595 = 40 %W. n = 30: about $715 = 48 %W. n = 40: about $950 = 63 %W.
- Run hard cap (TOTAL_CAP): $24 x n + $30 (judge and null). Start gate per PR in flight: 13 + 32.6 = $45.6.
- Without the re-use of run 1 (independent arms), add $4.6 per PR (+0.3 %W).
- Smoke (section 8): 1 seen PR, about $24 = 1.6 %W.

## 7. Evaluation plan (written before any run)

### 7.1 Arms, sets, order

- Arm A: frozen v4 (l3v1.py, FREEZE files). Fresh run inside this plan (no re-use of an older run).
- Arm B: v7 (l3v4.py on l3v2.py on l3v1.py). Fresh run.
- Sets: the "oldset" (older bug PRs, built separately; this design does not read it) and newset3 if it grows. All bug
  PRs that both arms complete. The set name is a stratum in the report.
- Contamination guard: oldset PRs can be older than the model training cutoff. A model can know the later fix. K = 3
  gives 3 chances to recall a known fix, so contamination favours B. Code tags each PR "pre-cutoff" (merged before
  the cutoff date of the model card) or "post-cutoff". The report gives b and c per tag (guard G4).
- Shared P0 (L3V3-ADJ lesson): P0 (s0 and dossier) runs one time per PR in the arm-A dir. Code copies p0.json, s0.json,
  s0/, pub/ and dossier/ to the arm-B dir. v7 does not change the dossier, so pub/ is byte-identical in both arms.
- Shared run 1 (common random numbers): run 1 of B has the same in_sha as the P1 calls of A (system, prompt, model,
  effort, budget, turns are equal; a $0 test checks this). Code copies the P1 generator records of A (not GAP, not
  provers) into agents/ of the B dir before B starts (the final {role}.json only, not .failed files; also keep/{role}
  if parse_out reads it). The frozen l3 call() returns a record from agents/{role}.json when its in_sha is equal
  (verified in l3_run.call; the key uses the requested budget, not the granted one). Effect: B = the same first
  draw as A + 2 more runs. The expected result of B does not change (run 1 is a v4 run in both cases), but the noise of
  the comparison is much smaller (section 7.6). Provers, GAP, intent, tracer and pair checks of B are fresh calls.
- Cost ledger (L3V3-ADJ lesson): the copied records stay in agents/, so agent_spent and CAP_PR of B behave as a
  stand-alone v7 run. Each copied record has shared_from = "A". The run ledger, TOTAL_CAP and the start gate skip
  records with shared_from. The report gives usd_b_paid (this run) and usd_b_full (paid + shared = the cost of v7 alone).
- Order: A runs first on each PR (B needs A's run 1). Both arms of a PR run in sequence, in the same session window.
- Separate run dirs for A and B (cache keys do not include the dir content). An infra stop resumes only the stopped
  arm, from its cache. A completed arm never runs again.
- A PR counts only if both arms complete. Fewer than 20 PRs: descriptive report only, no decision.

### 7.2 Judge

- The frozen judge (judge_l3 -> judge_step5), unchanged, on alerts-all.json of each arm.
- Blind: one batch for both arms, items under a hashed tag, in a seeded random order, no arm name in the prompt. Alert
  texts of v7 have no new words, so no masking is needed (code checks: 0 hits of "run", "agreement" added by v7).
- Null control: judge_step5.null_pairs, the same wrong fixes for both arms.

### 7.3 Metrics and the choice of ONE primary

Primary: hits in the shown top 3 (product view). ADJ A6: a top-3 hit = grade 2 from the frozen judge on the shown
alerts (alerts.json, with the cut "Also at this spot" text, as the user sees it; judge_l3 default input), in the same
blind batch as the all-alerts items. "top3_from_all_judge" stays as a secondary number.
Reasons for this choice:
- The product shows 3 comments. A user sees only the top 3.
- Equal exposure: both arms show max 3 comments per PR, so the metric cannot rise only because B has more alerts. With
  K = 3, all alerts per PR rise by about 1.7 x, so the all-alerts metric is partly a volume metric for this change.
- Both changes act on it: C1 gives more and better-supported places, C2 orders them.
- Cost of the choice: the base rate is lower (v4 6/24 top 3 vs 9/24 all alerts), so the power is lower.

Secondary (report only, and guards where 7.4 says so):
- hits on all alerts (paired table b_all, c_all), with hits per alert;
- top-3 hits by own iid only (no merged credit), as a check against long "Also at this spot" texts;
- comments per PR (all alerts, top 3), null "yes" per arm, partial matches;
- split of C1 and C2 at $0: B with the v4 order (alerts-v4order.json), A with the v7 order (alerts-v7order.json);
- cost per PR (usd_b_paid, usd_b_full), wall time, provers per PR, OVER-PROVER-CAP and GROUPED counts, budget stops;
- the noise measure (7.8).

### 7.4 Guards (all $0, all necessary for ADOPT)

- G1 null: null "yes" of B <= null "yes" of A + 1.
- G2 all alerts: c_all - b_all <= 1 (B does not lose hits on all alerts).
- G3 (ADJ A7, replaced): false alarms on the 10 fixed clean PRs (step5-set.json "clean"), frozen verifier on the
  shown alerts; verified false alarms of B <= A + 3 (0.3 per PR). Runs only after an ADOPT result, before the freeze.
  The shown count per bug PR is a report number only.
- G4 contamination (ADJ A9): tag by the merge date of the earliest later fix against the latest training cutoff of
  all models in the run. On post-cutoff PRs, b3 >= c3. If there are fewer than 8 post-cutoff PRs, G4 is reported but
  does not decide, and the result text says "contamination not excluded".
- No cost guard (owner rule: bugs found decides). The hard caps of section 6 bound the cost.

### 7.5 Decision rule (fixed before the run; code hash in the prereg file)

Let b3 = PRs with a top-3 hit in B only, c3 = in A only. Exact McNemar on (b3, c3), one-sided (B > A), alpha 0.10.
- ADOPT: b3 - c3 >= 2 AND p <= 0.10 AND G1-G4. Then v7 becomes the frozen version.
- NOT SHOWN (direction positive): b3 > c3 and G1-G4 hold, but p > 0.10. v4 stays frozen. No claim of a gain. No
  pooling with later sets (ADJ A8). The report prints: "If v7 has no effect, this outcome comes in about 4 of 10
  runs (equal rates 5-10 %)."
- Futility stop (ADJ A8): after 15 complete PRs of the fixed list, stop if b3 <= c3 (result REJECT-EARLY).
- REJECT: b3 <= c3, or a guard fails. Keep v4.
Smallest b3 for p <= 0.10: c3 = 0 -> 4; 1 -> 6; 2 -> 7; 3 -> 9; 4 -> 10; 5 -> 12.

### 7.6 Power (honest statement; exact enumeration, rule of 7.5)

Chance of ADOPT for a B-only rate (columns) and an A-only rate (rows):

| n, A-only rate | B-only 10 % | 15 % | 20 % | 25 % |
|---|---|---|---|---|
| 25, 3 % | 0.13 | 0.32 | 0.53 | 0.70 |
| 30, 3 % | 0.18 | 0.41 | 0.63 | 0.80 |
| 40, 3 % | 0.28 | 0.56 | 0.79 | 0.91 |
| 25, 5 % | 0.09 | 0.23 | 0.41 | 0.59 |
| 40, 5 % | 0.17 | 0.41 | 0.65 | 0.82 |
| 25, 10 % | 0.03 | 0.11 | 0.22 | 0.37 |
| 40, 10 % | 0.05 | 0.17 | 0.34 | 0.53 |

No effect (equal rates 5-10 %): P(ADOPT) = 0.01-0.05; P(b3 > c3) = 0.37-0.43.
- With independent arms, the A-only rate is about 10 % (the idea runs are noisy, section 1). With the shared run 1,
  A-only comes only from prover, GAP and order differences; we expect 3-5 %. This is the main reason for the shared run.
- Plausible effect: C2 can recover some of the capped hits (set 2: 4 of 24 PRs lost a hit at the cap) and C1 can add
  places (literature: +5 to +16 points recall). The idea check found 0 new matches on 4 hard misses. So a B-only rate
  of 10-15 % is plausible. Then the power is about 10-40 % at n = 25-40.
- Statement for the report: at n = 25-40 the test shows only a large effect (B-only rate 20 % or more). The most
  probable outcome for a real but moderate gain is NOT SHOWN. A REJECT does not show that v7 has no value.

### 7.7 Before the run

- Freeze l3v4.py and fresh_run_v4.py (hashes in FREEZE-L3V4.json) and hash the decision code (GATE-PREREG-HASH
  pattern). No change after the first paid PR of the set, except a crash fix that does not change any output.

### 7.8 Free measure of run-to-run noise (K = 3)

Each B run has 3 v4-style idea runs (run 1 is exactly v4; runs 2 and 3 differ only by the seed). Code reports at $0:
- per PR: groups found by 1, 2 or 3 runs; pairwise line overlap between runs (Jaccard of the line sets);
- per B hit: the number of runs that have a member in the hit's root-cause group. The share of hits found by only 1
  run estimates the chance that one v4 run misses a hit that it can find;
- per PR: does run 1 alone (= the A draw) have an idea in the group of the B hit?
These numbers give the noise rate that the power table of v6 and v7 had to assume. They are a description, not a test.

## 8. Checks before the paid run

$0 tests (tests_l3v4.py):
- Frozen hashes of the l3, l3.1 and l3.2 files are unchanged.
- Arm A import gives the v4 prompt_sha and job plan.
- in_sha of each run-1 call of B equals the in_sha of the same call of A (prompt, system, budget, effort, turns).
- Runs 2 and 3: only the FILE ORDER line and the charter differ from run 1 (text diff test).
- Copy of run 1: the cache returns the copied records (0 model calls); agent_spent counts them; the run ledger skips
  records with shared_from.
- C2 key: unit tests (tested before untested; agreement order; GAP-only = 0; ties by tier, score, position); the cap,
  merge and "Also at this spot" text are equal to l3v1.cap_alerts except the order.
- alerts-all.json of B holds all alerts (no cut); alerts-v4order.json and alerts-v7order.json exist.
- Prover order and caps: pass 1 before pass 2; cap 48; GROUPED and OVER-PROVER-CAP members count for agreement.
- Hard caps: the reservations of one PR stay under CAP_PR $32.6; TOTAL_CAP and start gate.
- Decision code: the McNemar values and the smallest-b table of 7.5; guards G1-G4.
- Overfit lint: no new prompt text except the existing ORDER_TEXT; no digit run of 4 or more and no file name in it.
$0 replay (seen data, report only, no tuning): the C2 key on set 2 with K = 1 (agreement 1). It only checks that the
code runs. No rule changes after it.
Smoke (paid, about $24 = 1.6 %W, after the owner says go): A and B on 1 seen PR. Checks: run-1 cache hits, wall time,
budget stops, provers per PR, ledger values, file outputs. No hit is measured.

## 9. Files (planned; new files only)

- l3v4.py: imports l3v2 (which imports l3v1), calls configure() with the values of 3.5, adds run agreement, the C2
  key in show(), alerts-v4order.json, summary fields (runs per group, overlap, provers, caps). C2 caller context of v5
  is off.
- fresh_run_v4.py: from the fresh_run_v3.py pattern: plan, build-set (oldset, newset3), shared P0 copy, shared run 1
  copy with shared_from, go, status, judge (one blind batch), null pairs, report with 7.3-7.8, freeze, check.
  Subscription only (refuses ANTHROPIC_*). Paid commands need --go.
- tests_l3v4.py: section 8.
- No prompt file: v7 uses prompts_l3v2.py (= v4 texts + ORDER_TEXT for runs 2 and 3).

## 10. Open risks

- C1 may not reach hard misses (idea check: 0 of 4). The gain may be small.
- More alerts per PR (about 1.7 x) make the all-alerts list longer. The primary metric (top 3) is not affected by the
  volume; G2 and G3 protect the rest.
- C2 is untested with cross-run agreement. A tested alert with agreement 1 still ranks above an untested alert with
  agreement 3 (spec).
- O2 does not prove a third distinct idea on one line. v4 proves all ideas of its single run.
- Shared run 1 removes the random arm order (A always first). Both arms run in the same window, so the effect is small.
- Contamination of the oldset favours B (3 draws). G4 and the per-tag table show it.
- Low power (7.6). The most probable result for a moderate gain is NOT SHOWN.
- Cost: about 2.4 x v4 per PR; the A/B run needs 40-63 %W for n = 25-40.
- Noise data in section 1 come from 4 seen PRs, and one of the 3 runs was a v5 run (effort max + caller context).

## 11. Not changed

Dossier code, jobs, lenses, charters (except the run rotation), prompt texts, effort high, models, gates (D5 and the
l3.1 stub gate), provers, intent check, tracer, pair check, show rule and tiers, cap of 3, judge, hit rule, null
method, quota guards, subscription-only access.

## 12. Questions for the review panel

1. Shared run 1 (common random numbers): accept, or independent arms (+$4.6 per PR, lower power)?
2. Prover policy O2 with cap 48: accept, or O1 (full union, +$3.2 per PR)?
3. Primary = top-3 hits: accept, or all-alerts hits with a volume guard?
4. Binary test-backed key, then agreement, then tier: accept, or the full tier before agreement?
5. G4 contamination guard: keep, and is 8 post-cutoff PRs the right limit?

## 13. Adjudication (2026-10-31)

Full table and reasons: review/L3V4-ADJ.md. The changes to this design:

- A1 Go/no-go before the A/B (new step, after the smoke). Spec in L3V4-ADJ.md section 2. 8 seen set-2 miss PRs, runs 2
  and 3 only (P1), frozen judge on idea lists. GO only if M1 >= 2 and M1 - M1_null >= 2. Cost about 5.3-6.3 %W, hard
  cap $100 (6.7 %W). NO-GO = no A/B, v4 stays.
- A2 Run-1 parity. B gets one shared store: all agent records of A (generators, provers, retries, intent, tracer, pair
  checks) and their keep/ dirs, each with shared_from = "A". A wrapper of call() in l3v4 uses a shared record only
  when role and in_sha are equal; else it makes a fresh call (no SystemExit). P2 of B: pass 0 = all ideas with a run-1
  member, in the P2 order of A, never cut; then O2 (pass 1, pass 2) for the other ideas. The cap of 48 counts all
  provers, but cuts only pass 1-2. Report per PR: run-1 roles not shared, and A-hit iids that are not a B alert.
- A3 Prover sharing = part of A2 (the iid and the prover prompt do not depend on the run; verified in code).
- A4 run_of(): l3v4 sets the regex to "\.r(\d+)(?:-rerun)?$" and treats GAP as run 0 (unit tests). Today the idea
  sources and the p1 agent keys use the job role, so agreement is not wrong now; the fix protects code that reads
  agent file roles (copy and ledger).
- A5 C2 key: tier rank, then run agreement, then code score, then position (section 4). Names: agent_agreement (l3v2
  prover order) and run_agreement (C2).
- A6 Primary = grade 2 on the shown top 3 judged directly (alerts.json), section 7.3.
- A7 G3 = clean-PR false-alarm guard after ADOPT and before freeze (section 7.4). About 17 %W, only after ADOPT.
- A8 Fixed PR list and n_max = 30 (oldset + newset3, code builds the list in a seeded order, hash in the prereg; no PR
  is added later). No pooling. Futility stop at 15 PRs if b3 <= c3. Main power case: A-only 5-10 %.
- A9 Cutoff tag: earliest later-fix merge date against the latest training cutoff of all models in the run. Count
  post-cutoff PRs at $0 before go; write the count in the prereg. G4 decides only with 8 or more.
- A10 Drop-out: if A completes and B stops on wall time or budget, B counts as it is. Report stops per arm.
- A11 Budgets: run-1 budgets of B = gen_budgets(run-1 jobs) with the v4 cap (exact cents). TOTAL_CAP = $30 x n_max +
  $40. The start gate adds DUP_RESERVE. A new run ledger in fresh_run_v4 skips shared records (agent_spent unchanged).
- A12 Text: the prover room is CAP_PR minus the real spend, not a fixed $10. FILE ORDER lists all changed files, not
  the slice files. The noise data are 4 hard-miss PRs and one run was v5. Overfit lint checks the ORDER_TEXT template
  only. Expected wall time: about 2 h per PR for A + B; at n = 30 about 2-2.5 days.

Cost plan (1 %W = about $15): smoke 1.6 %W; go/no-go 5.3-6.3 %W; A/B about 1.4-1.6 %W per PR = 43-47 %W at n = 30,
about 22-24 %W if the futility stop comes at 15; clean guard about 17 %W only after ADOPT.
