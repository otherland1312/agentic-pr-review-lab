# Reviewer v5 experiment design: repeated idea runs, max effort, caller and callee context (failed its check)

Version names (see [RESULTS.md](../RESULTS.md#version-names)): v3 = reviewer v3 (code name l3). v4 = reviewer v4, the
current reviewer (code name l3.1; files `*l3v1*`). v5 = this experiment (code name l3.2; files `*l3v2*`). The idea
check failed (see the result at the end of [DESIGN-L3V2-AMEND1.md](DESIGN-L3V2-AMEND1.md)). No fresh run was made.
In this copy, only the version names, the title and this note were changed.

Date 2026-10-27; updated the same day after two reviews and the adjudication (review/L3V2-ADJ.md, section 11).
v5 is v4 plus 3 generic changes (C1, C2, C3). The changes go in new files only. v3 and v4 files are frozen.
Before a paid fresh run, a cheap "idea-recall check" must pass (section 6). The check uses seen PRs. It is a gate, not a
claim. The claim needs the third fresh set (section 12).

Names used here:
- run dir: the folder of one measured run. Set 1 = newset-run/ (v3). Set 2 = newset2-run-v1/ (v4).
- idea generator: one agent of stage P1 (roles GEN, READERS, TEST-FIRST, DELETED, the lenses L-*, then the GAP wave).
- prover: the Sonnet agent of stage P3 that writes a replay test (must fail on the PR tree, pass on the base tree).
- same_root: the v3 function l3_run.same_root (same file, line +-3; same failure line when both ideas have tests).
- %W: percent of the weekly subscription limit. 1 %W is about $15 (set 1: $240.6 = 14.2-16.0 %W).

## 1. Problem (measured, counts only)

- v3: 11 of 39 hits (set 1). Loss stage of the 28 misses: no idea 25, gate 1, proof 1, intent 1.
- v4: 9 of 24 hits on all alerts, 6 of 24 on the shown top 3 (set 2). The cap lost 4 of 9 hits (all 4 "capped").
- The main loss is "no matching idea". The prover is not the main loss.
- Stored generator facts: v4 spends $5.2 per PR on generators (mean of 7.8 generators + GAP), $8.27 per PR in total,
  19.8 ideas per PR. 5 of 206 generator calls stopped at their budget (error_max_budget_usd). In v3 and v4 the P2
  exact merge merged 0 ideas (raw ideas = merged ideas on all 77 PRs).

## 2. Change C1: repeated idea runs at effort max

What:
- Each idea generator of v4 runs K = 3 times, independently. Run 1 keeps the v4 role names and prompt text (so run
  1 = v4 + effort max + C2). Runs 2 and 3 get a role suffix: READERS.r2, READERS.r3.
- Seed per run k >= 2 (code, $0): (a) a file-order line in the prompt ("FILE ORDER (run k)"), a shuffle of the
  reviewable changed files (no *.ee.* file, max 40) with seed sha256("<pr>|r<k>"); (b) the v4 charter classes are
  rotated by k-1 places in the class order (the natural charter is kept for run 1 only). Nothing else differs. The
  rotation is part of the seed: it gives other runs other classes to check first; it adds no new text.
- The GAP wave runs once, after all K runs, on the decision points that no idea of any run covers (v3 rule, unchanged).
- Effort 'max' for all P1 agents (generators and GAP). Provers, tracer, intent check and pair check stay 'high'.
  Check: sandbox.run_agent passes "--effort <value>" to the CLI. The CLI in the agent image (Claude Code 2.1.289) lists
  "low, medium, high, xhigh, max", so 'max' is valid. The v3 call() key (in_sha) includes the effort, so no v4 cache
  is used by mistake. Smoke call 2026-10-27 (sandbox, effort max): Sonnet 5.5 and Opus 5.5 both gave a normal
  "success" result; the transcripts show per_turn_effort_active; cost $0.07.
- How: l3v2 wraps l3_run.call_checked: for stage 'P1' it sets the configured effort. The frozen stage_p1 then runs
  all K x jobs in one thread pool (the global MX_AGENTS = 8 limit is unchanged).

Merge (existing same_root, no new rule):
- After the v4 P2 step, l3v2 groups ideas with l3_run.same_root(a, b) without test signatures. Without signatures
  same_root is true only for the same file and the same line. So P2 groups only same-line ideas.
- Nearby-line ideas from different runs stay apart for the prover. After the provers, show() merges them with
  same_root and the test signatures (state MERGED-SHOWN, v3 rule). C3 counts both kinds of merge.
- Group fields: members, agents (distinct generator calls = role + run; GAP = 1 agent), agreement = len(agents).

Prover budget (order and caps):
- Pass 1: one representative per group (the member with the highest v3 code score). Order: GAP-only groups last,
  v4 class_repeat last, then agreement (high first), then code score, then iid.
- Pass 2: max one more member per group, from another agent and with another trigger text (v3 trig_key), same order.
  It runs only if the budget has room after pass 1.
- Other members get state GROUPED. They are not proved. They count for agreement.
- Caps: MAX_PROVERS_PR = 48 Sonnet provers per PR (Opus SETUP retries as in v3). Budget per agent as in v4.
- Summary fields: n_ideas_raw, n_groups, n_pass2, n_grouped, n_open_budget, agreement histogram, generator calls that
  stopped at their budget (per run).

Budgets (code constants in l3v2.py):
- Nominal generator caps x 1.5 for effort max: Opus $2.4, Opus slice $1.8, Sonnet $1.2 (v3: 1.6 / 1.2 / 0.8).
- Generator cap per run $9 (the same value as arm X of the check). K = 3: GEN_PHASE_CAP = $27 (v4: $7 for one run).
  gen_budgets() scales all caps by one factor, as in v3.
- CAP_PR = $39.4 = generators 27 + GAP 2.4 + prover share 10. Provers can use what the generators leave.
- PR wall time 4 h (v3, unchanged). Risk: K = 3 x 8 agents at max effort run in 3 waves.

Choice of K = 3 (not 2):
- Evidence: SWR-Bench recall 13.9 -> 30.4 % with 10 runs, small gain after 5; CRBugBench +4.7 points with 5 runs.
  So the gain per extra run is still clear at run 3. The check does not test K (it runs K = 1); the benefit of K comes
  from the literature and from the fresh set.
- Cost: run 3 adds about $7 per PR (0.45 %W). One rule only (adjudicated): the fresh run uses K = 3 unless one max run
  costs more than $9 per PR in the check (mean generator spend of arm X; idea stage then over $27). Then K = 2.

## 3. Change C2: curated caller and callee context

What: code ($0, no agent) adds a section to pub/dossier.md (and dossier/c2.json):
"## Callers and callees of changed exported symbols (code-computed; windows, not whole files)".
- Symbols: dossier changed_symbols with exported = true, in .ts/.tsx/.mts/.cts and the script of .vue files, that
  exist in /repo. Dossier order (exported, removed, declared first). Max 10 symbols.
- Call sites: up to N = 3 per symbol. Source = the dossier "readers" files of the symbol (outside the diff). Non-test
  files first, one site per file first, then more. A site = a line that names the symbol and is not an import or export
  line. If readers is None (too many, or not searched), the symbol gets no call sites (built code: no rg fallback).
  Window: line -15 to +15.
- Callee definitions: up to 3 per symbol. Callees = names called in the symbol body on /repo (name( or new Name( ;
  body = from the declaration to the closing brace, max 200 lines). Resolve the name: local declaration in the same file,
  or the import line -> relative path, or a workspace package (l3_run.pkg_map) -> the file that declares it (v3 DECL
  rules). Callees that the diff does not change come first (the diff already shows changed ones). Window: 3 lines above
  the declaration to 20 lines below.
- Format: "file:start-end" header, then numbered lines from /repo. Overlapping windows of one file are joined.
- Caps: 600 lines and 32 KB in total (dossier.md median today 10.5 KB, max 16.4 KB). Over the cap: whole windows are cut
  from the end (last symbol first) and the cut is listed in caps_hit. No whole files.
- Bug class: defects that are not visible in the diff (wrong use by a caller; a callee contract the change breaks).
- Why general: callers and callees exist for any changed export. Evidence: data-flow slice 39.3 % vs diff 23.7 % key-bug
  inclusion (ICML 2025); bulk full files made models worse (SWE-PRBench), so only small windows.
- Prompt change: none for the generators (they already start with /pr/dossier.md). No text names a component or file.

## 4. Change C3: rank by agreement (report only)

Adjudicated: the shown top 3 keep the v4 order (l3v1.cap_alerts, unchanged). C3 is exploratory: l3v2 writes
alerts-c3.json with the top 3 by the review-B key (tier, -agreement, -min(support, 3), position), and the report
compares both orders from the same all-alerts judge at $0.
- agreement of an alert = number of distinct generator calls (role + run) over: the P2 group of the alert's idea, the
  P2 groups of ideas that show() merged into this alert (MERGED-SHOWN; l3v2 recomputes the target alert with the same
  same_root call, $0), and the SPOT-MERGED alerts of the cap step.
- Cost $0. alerts-all.json (all alerts before the cap) stays the PRIMARY measure, as in v4.
- $0 replay on set 2 (one run, so agreement = roles only; approximate, judge hit iids as in report-v1): the v4 order
  kept 5 of 9 all-alert hits in the top 3, agreement-first kept 4 of 9. So with one run, agreement is not better. With K
  runs the agreement signal is across runs (industry practice). To check this, the fresh run reports both top-3 orders
  from the same all-alerts judge at $0. C3 can become the shown order only in a later version, after the fresh set.

## 5. Cost per PR (fresh run, %W)

Unknown: the cost factor of effort max against high. Assumption 1.5 (range 1.2-2.0). The check measures it.

| Item | K = 3 | K = 2 |
|---|---|---|
| generators (v4 run $4.6 x 1.5 x K) | $20.7 | $13.8 |
| GAP (max) | $0.9 | $0.9 |
| provers, retries, intent, tracer (v4 $0.155 per idea; groups + pass 2) | about $7.4 (48 provers = the cap) | about $5.4 (35 provers) |
| total per PR | about $29 = 1.9 %W (range 1.6-2.4) | about $20 = 1.3 %W (1.1-1.7) |
| hard cap per PR | $39.4 = 2.6 %W | $30.4 = 2.0 %W |
| 24 PRs | about 46 %W | about 32 %W |

A 24-PR run at K = 3 needs about half a week of the limit. With the W stop at 0.78 it may need two weekly windows.

## 6. Idea-recall check (gate before any paid fresh run; adjudicated plan)

Question: does one v5 idea run (effort max + C2) name more of the later-fixed bugs than one fresh v4 idea run, on
the same PRs, where the stored v4 run had no matching idea?

Why a fresh control (main review finding): a stored miss plus new draws matches by chance. With 3 new draws this is
about 27 % per PR, so P(>= 2 of 4) is about 30 %. A paired fresh v4 run with the same number of draws (1 vs 1) has the
same chance, so the comparison is fair.

Arms (same code, flags in l3v2.py; idea stage P0-P2 only, no prover):
- X (tag icx) = v5 with K = 1: effort max, C2 on, v5 P2 order, own GAP. Generator cap $9, GAP $2.4: arm cap $11.4.
- C (tag icc) = v4 config, one fresh run: effort high, no C2, v4 budgets and P2, own GAP. Arm cap $8.6 (= v4).
- Both arms run on the same PR and the same prepared trees. Then the trees are deleted.

Sample:
- Pool: the 15 set-2 PRs that miss on all alerts (newset2-run-v1/report-v1.json).
- Step 0 (17 judge items, about $1.7): the frozen judge on the STORED v4 ideas of the 15 PRs (tag icv1). Idea-miss
  PRs = no grade 2. Order: sha256("20261027-l3v2-ideacheck|<pr>"). The first 6 are the sample (all if fewer than 6). The
  next PRs are reserve, used only when the trees of a PR cannot be prepared (logged).
- Judge input of an arm = ALL ideas of the arm (P2 ideas in prover order + grouped ideas; no top-3 cut).
- Null: 3 wrong fixes per PR (fixes of other set-2 bug PRs with no shared fix, same package first; seeded; the same
  fixes for both arms). The frozen judge grades them on both arms.

Hard cap: $88 total (5.9 %W), including step 0 and the judge. PR cap = min($20, $88 - spent - $1.5 judge reserve); the
two arm caps scale by the same factor. A PR starts only if spent + 1.25 x (mean cost per PR so far; first PR $14) <=
$88. Quota guards: quota_gate before each PR (W stop 0.78, H wait 0.55), quota_mid before each agent, the v3 judge
guard before each paid judge call. Expected: about $14 per PR, about $86 in total (plan estimate $84.5).

Pass rule (pre-registered; X, C = matched PRs, grade 2):
- PASS: X >= 2 AND X > C AND no null "yes" on X.
- WEAK: X > C but X < 2, OR a null "yes" on X. The owner decides.
- FAIL: X <= C. No fresh run. Go back to the design.

Reported at $0 (report.json): matched PRs per arm and a paired table; partial matches; null results per arm; cost per
arm, generator spend of one run and the cost factor max vs high (K = 3 cost = K x run cost + GAP); calls stopped at their
budget; P1 wall time; ideas per arm; C2 size and caps_hit; the prover-order rank of each matched idea (compare with the
cap of 48); the selection-bias note.

This is a gate on seen PRs, not a claim. Both arms are fresh draws on PRs that the stored v4 run missed, so the
selection bias is the same for both arms. The claim needs the third fresh set.

## 7. Files (new; no frozen file changes)

- l3v2.py: "import l3v2" imports l3v1 (which patches l3_run) and then patches in memory: jobs x K with run suffix and
  seed, call_checked effort for P1, budgets, C2 in stage_p0, P2 grouping and prover order (pass 1 / pass 2 / GROUPED,
  MAX_PROVERS_PR), C3 report (c3_rank, alerts-c3.json), summary fields, arm flags (configure: K, effort, C2, v2 P2,
  budgets, hard arm cap). `python3 l3v2.py plan` = $0 job plan from stored p0 files.
- prompts_l3v2.py: v4 texts + the file-order line + the C2 section header. Nothing else.
- fresh_run_v2.py: `idea-check plan | step0 [--go] | run [--go] | report` and `smoke [--go]`, own dir ideacheck-v2/
  (freeze of the v3, v4 and v5 files at step 0). It reads newset2-run-v1/newset-set.json and report-v1.json. The
  fresh-run commands for the third set come when that set exists.
  It does not read newset2-run/ (the stopped run). It refuses ANTHROPIC_* in the host env (subscription only; inside the
  sandbox, ANTHROPIC_BASE_URL points at the subscription proxy as in v3).
- tests_l3v2.py: 15 tests: frozen hashes; switch; v4 order kept for the top 3; configure and hard cap (worst-case
  reservations stay under the arm cap); PR cap = min; effort only in P1; jobs x K and prompts (run 1 = v4 text);
  stage_p1 with fake agents at K = 3; pass 1 / pass 2 / cap 48; the judge sees all ideas (judge_l3.findings, no cut);
  C2 windows, caps, no whole files, no *.ee.* file; C3 key; quota guards and no ANTHROPIC_ env; decision rule and pool;
  overfit lint.
- C2 and all code skip *.ee.* files (never read, never shown).

## 8. Not changed

Provers, gates (D5 + v4 stub gate), intent check, tracer, pair check, show rule, v4 classes, charters (except the
run rotation), lens texts, judge, hit rule, analysis code, quota guards (W stop 0.78, H wait 0.55), subscription-only
access.

## 9. Overfit check

- C1: K and effort come from papers, not from our data. The seed is a hash. No text is added except a file list.
- C2: window sizes and caps are round numbers set before any data look; the size cap comes from dossier sizes only.
  No prompt text. No file or component names.
- C3: the key follows the spec; the one-run replay (4 vs 5 of 9) did not change it. The fresh run measures both orders.
- No bug or fix text was read for this design. Data used: counts, PR numbers, spends, judge grades, dossier sizes.

## 10. Open risks

- Cost: effort max factor unknown; K = 3 may cost up to 2.6 %W per PR. The check measures one max run.
- Budget stops at max effort: more agents may stop at their budget and lose all output. The caps are 1.5 x; the check
  counts the stops.
- Idea flood: about 60 ideas per PR. Same-line grouping may group few of them (nearby lines stay apart). Pass 1 and the
  48-prover cap bound the cost; GROUPED members are never proved.
- Long idea lists make chance judge matches more likely (3 wrong fixes per PR on both arms; at K = 1 the lists have
  about equal length).
- C2 can distract (bulk context hurt in SWE-PRBench). Windows are small and capped. The check cannot split max and C2.
- C3 was not better in the one-run replay. It depends on cross-run agreement.
- The check is small (n = 6), uses seen PRs and is selected on v4 misses. It does not test K. It can stop a bad
  design; it cannot prove a good one.
- The hard cap holds for reservations; the CLI can overshoot the last turn of an agent by a small amount.
- Disk: 21 GB free with a 12 GB guard. The check preps one PR at a time.

## 11. Review changes (review/L3V2-ADJ.md)

- Control arm: a fresh v4 run (effort high, no C2, own GAP), paired on the same trees, 1 draw vs 1 draw. Before: the
  stored v4 ideas with 0 matches by selection (wrong null; PASS was possible from resampling only).
- Arm X: v5 at K = 1 (max + C2), not K = 3. The K benefit comes from the literature and the fresh set.
- Sample: 6 idea-miss PRs (was 4). Null: 3 wrong fixes per PR on both arms (was 1, on one arm).
- Pass rule: X must beat C (PASS / WEAK / FAIL as in section 6).
- Hard cap $88 with PR cap = min($20, cap - spent), own total cap (not the v3 $300 default); test added.
- $0 report items added (prover-order rank of matched ideas vs cap 48, idea counts, P1 wall time, stops at budget).
- Top 3 by the v4 order; C3 (review-B key) is report only.
- Downgrade rule (b) removed. K = 3 unless one max run costs more than $9 per PR.
- The third fresh set is named with its prep cost (section 12).
- Built code differs from the first draft in three small points: the file-order seed is per run (not per role); run 1
  keeps the v4 role names; C2 has no rg fallback for symbols without a reader list.

## 12. Third fresh set (for the claim)

- Name: newset3. Same method as newset2 (newset2/PLAN.md): fix PRs merged on n8n master after the last newset2 fix
  (2026-10-23), frozen attribution v3, blind label check with decoys, removal rule, then the bug PRs. Exclude every PR
  used before (newset, newset2, h2h).
- Size: newset2 had 177 fixes in 9 days and 24 bug PRs after labels. Fixes up to about 29-30 Oct give about 6-7 days,
  so about 120-140 fixes and about 15-20 bug PRs. The interval will be wide; state this.
- Prep cost (from newset2): attribution about $45-50 (about 3 %W), label check about 2-4 %W: about 5-7 %W in total.
- Run cost at K = 3: about 1.9 %W per PR, so 15-20 PRs cost about 29-38 %W. This fits one weekly window after the reset
  on 29 Oct.
- Decision rule: the v4 rule (primary = all-alerts hits, Clopper-Pearson 95 %; secondary = top 3 by the v4 order and
  comments per PR); C3 top 3 and the C1/C2 summary fields are reported only.
