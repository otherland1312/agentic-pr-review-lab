# L3V4 adjudication

Date 2026-10-31. Object: DESIGN-L3V4.md (reviewer v7). Reviews: L3V4-PRIMED.md (P-), L3V4-UNPRIMED.md (U-).
Code checked: l3_run.py (call, call_checked, agent_spent, Budget, gen_budgets, stage_p1, merge_exact, code_score,
prove_one, same_root, show, total_spent), l3v2.py (expand_jobs, run_of, group_ideas, order_ideas, configure,
gen_usd_by_run), l3v1.py (ALSO_MAX, cap_alerts), prompts_l3.py (prover_prompt), judge_step5.py (parse), judge_l3.py
(l3_alerts, fa_items), step5-set.json (clean list). Power numbers: exact enumeration ($0).
Not opened: newset2-run/, newset3 data, oldset/, sealed paths, ceiling/RESULT.json, taxonomy-aug20plus.jsonl,
reviewer-eval/state, attr-judge/step1/. No model call. No code.
Rule used: accept a change only if it protects the honesty of the result, removes a real bug, or saves cost.

## 1. Decision table

| ID | Finding | Decision | Reason (one line) |
|---|---|---|---|
| P-B1 | Go/no-go before the A/B | ACCEPT-MODIFIED | Sound as a necessary-condition test; made cheaper (8 PRs, no C2 part, per-run judge items, null rule); spec in section 2. |
| P-M1 | Five crowd-out channels after P1 | ACCEPT-MODIFIED | Verified (show() list order, O2, cap order, tracer, LINE_SHOW). Fix = pass 0 in A's order + shared store (A2); simpler than per-channel fixes. |
| P-M2 / U-M1 | Top-3 credit from one judge index | ACCEPT | parse() returns one finding_index; judge_l3 already judges alerts.json directly; small cost. |
| U-M2 | Merged credit for cut text | ACCEPT (by U-M1) | The direct top-3 judge sees the cut text that the user sees. |
| P-M3 | Agreement = "a run looked at this line" | ACCEPT-MODIFIED | Full tier first, agreement only inside a tier. The $0 C2 test on capped PRs is rejected (3-4 seen hits: noise and a tune risk). |
| P-M4 / U-M4 | G3 fails by construction | ACCEPT-MODIFIED | Drop G3 as a guard; shown count = report. The grade-0 noise guard of P-M4 is rejected (a grade-0 comment on a bug PR is not a false alarm). |
| U-M3 | False alarms not measured | ACCEPT (option b) | A fixed 10-PR clean set exists (step5-set.json, sha_clean) and judge_l3 fa uses it; run only after ADOPT, before freeze. |
| P-M5 / U-m8 | Cutoff tag date and model | ACCEPT-MODIFIED | Tag by earliest later-fix merge date vs latest cutoff of all models; downgrade of ADOPT to NOT SHOWN rejected, a fixed label is used. |
| P-M6 / U-B1 | n and PR list not fixed | ACCEPT | Optional stopping risk is real; fixed list, n_max = 30, hash before the first paid PR. |
| U-M5 | Pooling = optional stopping | ACCEPT | Delete pooling. A later set is a new test. |
| U-M6 | A-only too low; no futility stop | ACCEPT | Futility at 15 PRs (b3 <= c3) costs <= 0.02 power and stops 60-80 % of no-effect runs; main power case A-only 5-10 %. |
| P-m4 / U-M7 | Share run-1 provers | ACCEPT | iid = hash(file, line, trigger); prover prompt has no run field; the cache keeps it safe. Part of A2. |
| P-m1 / U-m1 | Copy of run 1 incomplete | ACCEPT-MODIFIED | Shared-store lookup by role + in_sha covers reruns and keep/; a missing record gives a fresh call and a flag. |
| P-m2 | gen_budgets float rounding | ACCEPT | Real (21/(3S) vs 7/S, cent floor); compute run-1 budgets from run-1 jobs with the v4 cap. |
| P-m3 | run_of() regex | ACCEPT-MODIFIED | The regex misses "-rerun" (verified), but idea sources and p1 agent keys use the job role, so today agreement is not wrong; fix it in l3v4 for file-role code. GAP -> run 0. |
| P-m5 / U-m9 | Drop-out of hard PRs in B | ACCEPT | Count B as it is on wall or budget stop; infra stops resume. |
| P-m6 | Prover $ room is not $10 | ACCEPT | stage_p3 cap = CAP_PR - TRACER_RESERVE minus all spend (verified); text fix. |
| P-m7 / U-m6 | Noise data from 4 hard-miss PRs | ACCEPT | Text note only. |
| P-m8 | Overfit lint scope | ACCEPT | Lint the ORDER_TEXT template, not the rendered prompt. |
| U-m2 | Ledger vs agent_spent | ACCEPT | total_spent() globs out-l3-*/ and would count shared records twice; new ledger in fresh_run_v4. |
| U-m3 | Code score role term | ACCEPT-MODIFIED | Verified (+5 per extra role, max +10). Text note; pass 0 uses A's order, so it affects only new ideas and the tie-break. |
| U-m4 | Two meanings of agreement | ACCEPT | Rename: agent_agreement, run_agreement. |
| U-m5 | Agreement on the same line only | REJECT | A new rule; agreement is now a tie-break inside a tier. Report the near-line rate at $0 in 7.8 only if free. |
| U-m7 | TOTAL_CAP has no room | ACCEPT | $30 x n_max + $40; gate adds DUP_RESERVE. |
| U-m10 | Total wall time | ACCEPT | Text: about 2-2.5 days at n = 30. |
| U small text | FILE ORDER scope; null sentence | ACCEPT | Text fixes. |

Overfit check (both reviews and this adjudication): no new prompt text, no content of a seen bug, no rule from hit
data. The go/no-go uses seen PRs but changes nothing after the data.

## 2. Go/no-go spec (A1)

Purpose: test the necessary condition of C1 before 22-47 %W: do runs 2 and 3 produce a matching idea on PRs where
v4 found nothing? NO-GO is strong evidence; GO is weak (seen PRs, idea level, no provers).

| Item | Rule |
|---|---|
| PRs | Code selects from the stored set-2 v4 report fields only: PRs with no hit on all alerts, not one of the 4 idea-check PRs, the first 8 in the stored set order. Code prints PR ids and counts only. The 4 idea-check PRs (0 matches in 8 draws) are reported next to it, not counted. |
| What runs | P1 runs 2 and 3 only (l3v4 seeds, effort high, frozen v4 prompts, v4 budgets). Run 1 = the stored P1 ideas of the set-2 v4 run (no call). P0 is copied. No GAP, no provers, no tracer. .git absence check on the trees. |
| Judge items | Frozen judge_step5, one blind batch, hashed tags, seeded order. Per PR 3 items: the idea list of run 1, of run 2, of run 3 (idea_sentence + file:line, GAP left out). Plus the same 3 lists against judge_step5.null_pairs (wrong fix). |
| M1 | PRs where the run-1 item has grade < 2 and the run-2 or run-3 item has grade 2. M1_null = the same count on the null items. |
| GO | M1 >= 2 AND M1 - M1_null >= 2. Else NO-GO: no A/B, v4 stays frozen, report the counts. |
| Report only | PRs where the run-1 item has grade 2 (loss is in the provers, not the ideas); partial counts. |
| Discrimination | P(GO) for a per-PR rate of a new match: 0.19 at 10 %, 0.50 at 20 %, 0.74 at 30 %, 0.96 at 50 %. The A/B needs about 50 % to have power, so this split is useful. |
| Freeze | Code, seeds, PR rule and GO rule hashed before the first call. No change after the data, also not after GO. Set-2 PRs never enter the A/B list. |
| Cost | 8 PRs x 2 runs x $4.6-5.7 = $74-91, judge (48 items) about $3-5. Total about $80-95 = 5.3-6.3 %W. Hard cap $100 = 6.7 %W. |

Why cheaper than P-B1 (7-8 %W): the capped-PR part (M2) is dropped, because 3-4 seen hits cannot test a rank key and a
key choice from them is a tune on hit data. Per-run judge items replace one item with 54 ideas, because one
finding_index cannot tell if run 1 also matched.

## 3. Other owner questions (short)

- Run-1 parity: take it. With the shared store and pass 0, B starts from the same alerts as A. Then c3 comes from C2
  and from new competing alerts, which is the treatment. It is also cheaper (B pays no run-1 provers). Residual A-only
  channels: A's GAP ideas (B's GAP sees other points) and the second-tier loop of show().
- Top 3 judged directly: primary. The all-alerts judge stays for G2 and the C1/C2 split.
- G3: replaced by the clean-PR guard (10 fixed seen clean PRs, both arms, shared run 1, frozen verifier): verified false
  alarms of B <= A + 3. Seen PRs are acceptable for a guard (both arms equal). About 17 %W, only after ADOPT.
- Fixed list: oldset + newset3, code builds the list (seeded order, hash in the prereg), n_max = 30. Fewer than 20
  complete: descriptive. No pooling. Futility at 15. P(ADOPT) at n = 30 with the futility stop: 0.11-0.29 for B-only
  10-15 % and A-only 5 %; 0.49 at B-only 20 %. No effect: 0.00-0.02.
- Cutoff tag: earliest merge date of the later fix(es) vs the latest training cutoff of all models in the run (from the
  model cards; dates in the prereg). Role for the oldset: a stratum; G4 decides only with 8 or more post-cutoff PRs;
  with fewer, the result text has "contamination not excluded".
- run_of(): see A4 in the table.

## 4. Build list before any paid call

1. l3v4.py: configure (k = 3, effort high, c2 off, v2_p2, run_gen_cap 7, usd_scale 1, prover_share 10); run_of fix;
   shared-store call wrapper (role + in_sha, shared_from = "A", keep/ copy, fresh call on a miss); pass 0 in A's P2
   order + O2 for the rest, cap 48 cuts only pass 1-2; run-1 budgets from run-1 jobs; run_agreement (GAP = 0); C2 key
   (tier, run_agreement, score, position); alerts-v4order.json, alerts-v7order.json; summary fields.
2. fresh_run_v4.py: fixed list build + hash; post-cutoff count; shared P0 + shared store copy; run ledger that skips
   shared records; TOTAL_CAP $30 x n_max + $40, start gate with DUP_RESERVE; one blind judge batch (shown top 3 per
   arm, all alerts, null); report (7.3-7.8, run-1 not shared, A-hit iids lost in B, stops per arm); decision code with
   McNemar, futility at 15, G1, G2, G4; clean guard command (only after ADOPT); go/no-go command (section 2).
3. tests_l3v4.py ($0): section 8 tests plus: run_of with "-rerun" and GAP; shared store hit and miss (no SystemExit);
   pass 0 equal to A's P2 order and never cut; run-1 budget cents equal to A; prover in_sha of a run-1 idea equal in A
   and B; ledger skips shared; futility and GO rules; lint on the ORDER_TEXT template.
4. Hash files: FREEZE-L3V4.json (l3v4.py, fresh_run_v4.py), prereg with the decision code, the go/no-go rule, the A/B
   PR list and the post-cutoff count.
5. Order of paid steps, each after an owner "go": smoke (1 seen PR, 1.6 %W) -> go/no-go (5.3-6.3 %W, cap 6.7 %W) ->
   if GO: A/B (22-47 %W, cap 63 %W) -> if ADOPT: clean guard (about 17 %W) -> freeze.
