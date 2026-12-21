# L3V3 adjudication

Version names: l3.3 = reviewer v6 experiment, l3.1 = reviewer v4 (see [RESULTS.md](../RESULTS.md#version-names)).
Result: the go/no-go check gave NO-GO, so no A/B run was made (RESULTS.md section 6). In this copy, only this note is
new. Paths such as review/, ceiling/ and out-* refer to the original research folder; most are not in this repo.

Date 2026-10-29. Object: DESIGN-L3V3.md (l3.3 = l3.1 + repo explorer brief, A/B on set 3).
Inputs: L3V3-PRIMED.md (P: 1 blocker, 5 major, 10 minor), L3V3-UNPRIMED.md (U: 1 blocker, 8 major, 14 minor).
Code read: l3_run.py, l3v1.py, l3_dossier.py, sandbox.py, prompts_l3v1.py, prompts_l3.py, fresh_run_v1.py,
ceiling/RESULT.md. Not opened: newset2-run/, newset3/, sealed paths, ceiling/RESULT.json, taxonomy-aug20plus.jsonl,
reviewer-eval/state, attr-judge/step1/. No model call. No code written.
Rule: accept a change only when it protects the honesty of the result or makes the plan run. No seen-bug content in
prompts. The accepted changes are in DESIGN-L3V3.md; section 13 has the short table.

## Verification against the code

- stage_p0 (l3_run.py 574-617) runs R.s0 in each run dir (fresh set: no out-s0-step5 copy). to_md ends with
  "Time {seconds} s." (l3_dossier.py 674). So two P0 runs give different dossier.md bytes. P-B1 / U-M3 confirmed.
- exported() = line matches "^\s*export\b" (l3_dossier.py 222). A class method never has it. U-B1 confirmed.
- agent_spent reads only agents/ (and agents-old/); total_spent and the run_many gate use it. P-M1 confirmed.
- call() in_sha = system, prompt, model, effort, budget, turns; dossier.md is not in it. P-M2 / U-M2 confirmed.
- review() sets deadline before stage_p0 (l3_run.py 1666-1668). P-m9 / U-m1 confirmed.
- quote_at has min_len (default 8, used with 12 elsewhere). P-M5 confirmed.
- sandbox ALLOWED_TOOLS is global (Read, Grep, Glob, Bash, Write); audit() checks against it; run_agent timeout 3600.
  P-m5 / U-m13 confirmed.
- *.ee.* appears only in l3v2.py. P-m4 confirmed.
- Dossier guidance list includes cubic.yaml, copilot-instructions, .claude/skills, .cursor/rules. U-m5 confirmed.
- Intent, prover, tracer, dup calls get prdir = {d}/pub. U-m9 confirmed.
- Dossier JSON has routes_changed, events_changed, surfaces; no config-key field. P-m10 / U-m3 confirmed.
- ceiling/RESULT.md: REPO = 6 PRs, 2 of them adjudicated from A/B disagreement. P-m3 confirmed.
- ADOPT-WEAK null chance: with equal discordance rates, P(b > c) = (1 - P(b = c)) / 2; at n = 25, 5 % each way this is
  about 0.37 (Poisson check). U-M5 value confirmed.

## Owner questions

| Question | Decision | Reason |
|---|---|---|
| Shared P0 for both arms | ACCEPT | Free to remove; s0 flakes and the time line are a second difference between arms. |
| Target selection (methods/helpers) | ACCEPT-MODIFIED | Take all code kinds, rank removed > exported > n_readers_outside_diff; without this the main mechanism misses most backend changes. |
| Target cap vs turn budget | ACCEPT-MODIFIED | 6 targets (4 symbols + 2 names), skip non-applicable questions, about 5 calls per target; 12 x 6 x 3 cannot fit 40 turns. Write-to-scratch fallback rejected (more tools, more code). |
| Guard against "more alerts" | ACCEPT-MODIFIED | Two $0 guards in ADOPT: mean all-alerts B <= 1.3 x A, and top-3 c3 - b3 <= 1. Both are computed from the existing all-alerts judge. |
| ADOPT-WEAK under no effect (~0.4) | ACCEPT-MODIFIED | Rename to NOT SHOWN; l3.1 stays frozen; report prints "if the explorer has no effect, this outcome comes in about 4 of 10 runs". No second noisy condition. |
| Go/no-go on set-2 REPO misses | ACCEPT-MODIFIED | No leak (set 3 untouched; judge sees fix, builder does not read reasons). Overfit only if tuning follows: freeze prompt and target rule before it, never change after. Stop if "yes" < 2 of 6. In-sample, so go = weak, no-go = strong. 0.5 %W can save a 16-30 %W run. |
| Re-use an existing l3.1 run as arm A | FORBID | Breaks same window, random order and one blind judge batch. A planned l3.1 set-3 run runs as arm A inside the plan. |

## Primed review

| ID | Decision | Reason |
|---|---|---|
| P-B1 shared P0 | ACCEPT | Verified; see owner table. |
| P-M1 explorer spend outside accounting | ACCEPT | The cost guard reads usd; without usd_total it understates B by about $1.1 per PR. |
| P-M2 no explorer cache, non-idempotent insert | ACCEPT | A resume can mix two briefs with cached P1 output; cache + rebuild from pristine copy is small. |
| P-M3 metric rises with more alerts | ACCEPT-MODIFIED | Guards G3 and G4. Clean-PR false-alarm count dropped: set 3 is bug PRs only. |
| P-M4 turn budget | ACCEPT-MODIFIED | Cap 6 targets, one stop rule in turns; smoke adds coverage measures. |
| P-M5 weak quote check, free text reads as fact | ACCEPT-MODIFIED | min_len 12 + identifier token; header says descriptions are not checked. Target-name-in-quote rejected (aliases, destructuring); differences cap per brief rejected (small gain). |
| P-m1 overfit lint weak | ACCEPT-MODIFIED | Token lint from titles read at test time. Package names from /repo rejected (needs trees in tests). |
| P-m2 Q2 mirrors a set-2 category | ACCEPT | Text note in section 10; class is general, set 3 fresh. |
| P-m3 ceiling count soft | ACCEPT | Verified; text in section 1. |
| P-m4 *.ee.* not an l3 rule | ACCEPT | Verified; text. |
| P-m5 per-call tool list not audited | ACCEPT | One argument; else a Bash call passes the audit. |
| P-m6 "no s0" false | ACCEPT | Text only; same mount as generators, no leak. |
| P-m7 no leak | ACCEPT | Add .git absence test; cheap. |
| P-m8 quota rule conflict | ACCEPT | One rule: resume only the stopped arm; prevents a choice between draws. |
| P-m9 wall clock | ACCEPT-MODIFIED | Drop the claim; no review() patch (mean wall 38 min of 4 h). |
| P-m10 numbers and text | ACCEPT | Cost range, %W range, power text, no config keys, idea-level attribution, provenance, prereg hash, arm order int % 2, n < 20 descriptive. |

## Unprimed review

| ID | Decision | Reason |
|---|---|---|
| U-B1 methods dropped | ACCEPT-MODIFIED | Verified; ranking + $0 target-count test on stored dossiers before the run. |
| U-M1 scope vs turns, stop loses output | ACCEPT-MODIFIED | (a) cap 6, (b) fewer calls, (d) smoke on 2 PRs with most targets: accept. (c) Write to /scratch: reject (complexity; smaller scope fixes the cause). |
| U-M2 resume mixes briefs | ACCEPT | Same as P-M2; brief_sha check on resume. |
| U-M3 arms do not share P0 | ACCEPT | Same as P-B1. |
| U-M4 primary rewards more alerts | ACCEPT-MODIFIED | Same as P-M3 (G3 1.3 x, G4 top-3). |
| U-M5 ADOPT-WEAK under no effect | ACCEPT-MODIFIED | NOT SHOWN + stated chance; no extra condition. |
| U-M6 attribution biased | ACCEPT | Idea-level link plus arm-A base rate; $0. |
| U-M7 re-use breaks pairing | ACCEPT | Forbid re-use. |
| U-M8a idea-level judge measure | REJECT | New judge pass and new weight; the go/no-go answers the mechanism question cheaper. |
| U-M8b go/no-go on set-2 misses | ACCEPT-MODIFIED | See owner table. |
| U-m1 wall clock | ACCEPT-MODIFIED | Drop the claim. |
| U-m2 cost records | ACCEPT | Same as P-M1. |
| U-m3 config keys | ACCEPT | Verified; dropped. |
| U-m4 removed symbol tree | ACCEPT | Target line names /base for removed symbols. |
| U-m5 guidance list, undetected reads | ACCEPT | Re-use dossier list; $0 transcript path check -> VOID. |
| U-m6 Grep in node_modules | ACCEPT | Prompt line (general format rule) + smoke measure. |
| U-m7 render quotes, cut order | ACCEPT | Q3 asks for defining lines; render them. |
| U-m8 added flag | ACCEPT | Needed to enforce the cap of 2. |
| U-m9 checks can read dossier.md | ACCEPT | Verified; text. |
| U-m10 judge masking | ACCEPT | Protects blinding; $0. |
| U-m11 dossier line 3 | ACCEPT | Risk text only; l3.1 bytes must not change. |
| U-m12 overfit lint | ACCEPT-MODIFIED | Same as P-m1. |
| U-m13 timeout | ACCEPT | Pass 900; state cost on timeout. |
| U-m14 power text, quota rule, provenance | ACCEPT | Text and fields. |
| U convergence note | ACCEPT | Report-only via attribution; no rule. |

## Must be built before the paid smoke ($0, tests_l3v3.py green)

1. sandbox.py: optional "tools" for run_agent and audit(); default unchanged.
2. l3v3.py: target selection (6, ranking, /base for removed, added-flag cap), explorer_call() (l3 call steps, spend in
   explorer/, in_sha cache), code check (quote_at min_len 12 + identifier, path rules with dossier guidance list,
   *.ee.*, diff rule, limits, size cap, cut order, difference rule, verdict_words), render (quotes for caller, callee,
   contract, other side; new header), idempotent insert from pristine dossier, transcript path check (VOID),
   explorer_state, usd_explorer, usd_total, brief_sha, prompt and code sha in p0.json and summary.json, arm flag.
3. prompts_l3v3.py: section 3.5 prompt with the adjudicated budget and node_modules lines.
4. tests_l3v3.py: section 8 $0 tests, incl. frozen hashes, arm-A prompt_sha and job plan, byte-identity on failure,
   idempotent insert, cost accounting, audit list, token overfit lint, target-count report on stored dossiers.
Before the paid A/B (not before the smoke): fresh_run_v3.py with shared P0 copy, arm order, masking, guards G1-G4,
outcome rule, go/no-go command; freeze + prereg hash after the smoke; .git absence test on set-3 trees.
