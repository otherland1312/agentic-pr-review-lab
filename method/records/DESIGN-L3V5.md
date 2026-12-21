# l3.5 design (reviewer v8): frozen v4 + a pre-PR knowledge base

Date 2026-11-12. **Status: ADJUDICATED and PREREGISTERED** (review/L3V5-ADJ.md; reviews L3V5-PRIMED.md and
L3V5-UNPRIMED.md). The ordered change list 1-15 of the adjudication is applied (section 13). The prereg file
PREREG-L3V5.json holds the sha256 of all code, prompts and decision code. A change after the prereg is a new variant;
the only exception is an S1 format fix, recorded as an amendment before any S2 call. No paid call and no agent run
happened. Only $0 checks ran (section 11).

l3.5 = frozen reviewer v4 (code name l3.1) + ONE change: a knowledge base (KB) of pre-PR facts. Code selects units of
repository text from the PR's /base, an extractor writes facts from these units without any knowledge of the PR, and
code adds the facts as a capped section to the prompts of some v4 stages. All other parts stay as in v4.

Names used here:
- v4 = l3.1 (l3v1.py, prompts_l3v1.py). v5 = l3.2, v6 = l3.3, v7 = l3.4 (failed variants). v8 = l3.5 (this file).
- unit: a short piece of repository text that code cuts out: one doc section, one rule-like comment with the
  declaration below it, one configuration entry, one unique constraint.
- fact: one rule, reason, contract or documented outside behaviour that a unit states: class, claim (one sentence),
  quote (1 to 3 exact lines of the unit), place.
- /base: the PR's parent tree (no .git). /repo: the PR tree.
- PR-blind: the extractor gets unit text only. It gets no PR number, no diff, no title, no mount, no tool.
- newset4: the test set. This design did not open any newset4 data file.
- %W: percent of the weekly subscription limit. 1 %W is about $15.
- hit: the frozen judge (judge_l3 -> judge_step5) gives grade 2 to an alert for the later fix of the PR.
- CP: Clopper-Pearson exact 95 % interval.

## 1. Why (measured facts and lessons)

What the misses need (seen sets; classes only; no fact from them goes into the KB):
- FAIL-A (12 misses of set 1): 5 need product intent or provider knowledge, 4 need a rendered UI, 3 need code
  reading only. In 6 of 12, pr.md or a PR test stated the wrong behaviour as the goal. In 2 of these, a correct idea
  was reproduced and then dropped by the intent check or by the gate "a PR test line asserts the /repo value".
- FAIL-B (11 misses): 4 need design or copy taste, 2 need domain or runtime knowledge, 2 need code plus intent, 3 need
  code reading only (one with a repo convention).
- Step 5 (14 misses): the agents mostly saw the bug area and closed the idea with a general dismissal rule.

Lessons of the failed variants:
- v5 (effort max + code-cut caller and callee windows): 0 vs 0 matched PRs in the idea check.
- v6 (explorer agent per PR, facts about callers, callees, contracts, tests): quotes passed the code check in
  97-100 %, but the go/no-go judge found the needed fact in 0 of 6 briefs. An agent that reads the code around the diff
  collects what the reviewers can already find.
- v7 (K = 3 idea runs): go/no-go M1 = 0 of 8 (runs 2 and 3 found no new match on 8 seen misses).
- Common lesson: the misses are bound by KNOWLEDGE (intent, conventions, invariants, outside systems), not by search
  or sampling. A cheap go/no-go on seen misses stopped two expensive A/B runs. v8 keeps such gates (section 8).

What v8 does differently:
- The facts come from text that STATES rules (docs, rule comments, config docs, constraints, written review rules).
- Units of the PR's changed files get no score: the reviewers read these files already (v6 lesson).
- The extractor is PR-blind. Code, not an agent, selects the units and the facts.

Limit, stated before the run: the KB carries only what the repository writes down. Product intent that nobody wrote
down, design taste and rendered UI are out of its reach.

## 2. What changes against v4

| Item | v4 (arm A) | v8 (arm B) |
|---|---|---|
| P0 dossier, s0, jobs, lenses, charters, budgets, effort, models | v4 | the same (shared P0 copy) |
| KB (before arm B) | none | per PR: units from /base, top 100 by the D1 order, PR-blind extraction, facts frozen by sha256 |
| P1 generator and GAP prompts | v4 text | v4 text + section "PRE-PR KNOWLEDGE" (max 6 KB, 20 facts) BEFORE the last instruction line |
| P3 prover prompt | v4 text | v4 text + "PRE-PR FACTS near this idea" (max 2 KB, 6 facts) before the last instruction line |
| PROVER_SYS | v4 | v4 bytes; only for ideas with near facts, the contract JSON gains the field "kb" |
| intent check and the gate "a PR test line asserts the /repo value" | drop | drop, except the narrow KB-OVERRIDE (section 6.3) |
| tier of a KB-OVERRIDE alert | - | at most second tier (rank 1) |
| INTENT_SYS, TRACER_SYS, DUP_SYS, all other gates, show rule, cap, judge, hit rule | v4 | the same bytes |

With an empty selection, every system text and prompt of B is byte-identical to A (tested).

## 3. The knowledge base

### 3.1 Units (kb_build.py)

| Unit kind | What code cuts out | Fact by |
|---|---|---|
| DOC | one heading section of a .md or .mdx file (max 60 lines, min 80 characters; not in test folders) | extractor |
| RULE | one comment block in non-test code with a rule word, plus the next 2 code lines | extractor |
| CFG | an @Env('NAME') configuration entry with its doc comment and default | code (template) |
| UNIQ | a unique constraint line with 3 lines of context | code (template) |

Rule words (general): must, never, always, only, do not, should, required, invariant, unique, idempotent, assume,
guarantee, because, so that, note, important, warning, deprecated, backward compatible, limit, rate, retry, timeout,
paginate, order, stable, immutable, case sensitive, "returns empty / null / error", throws, security, permission,
scope, secret.

Never read (kb_build.SKIP): node_modules, dist and build output, lock files, CHANGELOG, snapshots, locale data,
enterprise code (every *.ee.* file and every .ee/ or *.ee/ directory; owner rule), AGENTS.md and CLAUDE.md, .claude/,
.cursor/, .agents/ except .agents/review-rules/ (written review rules are DOC units), copilot instructions, generated
text (docs/generated/), and vendored third-party code (vendor/, third_party/, packages/@n8n/typeorm/).

### 3.2 Knowledge classes (general nouns only; adjudication item 3)

| Class | Meaning (verbatim from kb_build.KCLASSES) |
|---|---|
| DECISION | a stated design choice and its reason |
| INVARIANT | a property that must stay true over time or on all paths |
| CONTRACT | what a function, API type, event, stored format or setting promises or requires, and who depends on it |
| CONVENTION | a repository rule for how a kind of change is done |
| EXTERNAL | behaviour of an outside system or library as this repository documents it |
| RUNTIME | a fact about the build or the runtime environment |
| POLICY | an access, privacy or security rule |

### 3.3 Unit order per PR (adjudication D1; l3v5.rank_units)

1. Names: changed symbols, changed events, route ends, env-like names on added lines; min 4 characters; the dossier
   common-word list is removed.
2. Rarity: a name counts only when 20 or fewer /base units contain it.
3. Score: units in the PR's changed files get no score. +4 per rare name in the unit text (max 2), +3 same dir, +2
   parent dir, +1 same package. Outside the touched packages, and in root docs/, a unit needs a rare name.
4. Order: score, then sha256("20261112-l3v5-ord|<pr>|<unit sha>"). No class or path in the key.
5. The top 100 units go to the extractor. For the go/no-go, 40 null units are drawn by
   sha256("20261112-l3v5-null|<pr>|<unit sha>") among the scored units outside the top 100.

### 3.4 Extraction (PR-blind; adjudication D3 and D5)

- Call path kb_build.run_extract: one docker run of the agent image with NO volume mount (no /repo, /base, /pr,
  scratch), `--tools ""`, `--max-turns 1`, the subscription proxy network mx-internal and the dummy token. A tool
  call makes the call void. A $0 test asserts the argv. sandbox.py is frozen, so the path is in kb_build.py.
- Model Sonnet 5.5, effort medium, budget $0.40 per call. Batches of max 40 KB hold units of ONE PR only, in the
  seeded order sha256("20261112-l3v5-batch|<key>|<unit sha>"). The prompt shows unit id, kind, path:line and text.
  No cache across PRs (each PR has its own call dir).
- Prompt kb_build.EXTRACT_SYS: rules that the unit STATES, max 3 facts per unit, a verbatim quote, a claim that uses
  only names of the unit, an empty list for most units.
- Code check (kb_build.check_fact): known unit; one of the 7 classes; claim 1-220 characters; quote 12 or more
  characters, max 3 lines, a normalised substring of the unit; every identifier-like token of the claim is in the unit.
- CFG and UNIQ facts come from code ($0).
- Freeze: the facts file of each PR (with unit_rank) and FACTS.json (sha256) are written before any use and never
  overwritten (kb_build.freeze_facts refuses a different file).

### 3.5 Fact selection per PR (l3v5.select)

Order: unit rank, then sha256("20261112-l3v5-ord|<pr>|<fid>"). Caps: 20 facts and 6 KB per PR; 3 per unit; 6 per
file. T2 assert: every unit text is present byte for byte in /base at the same path (true by construction, because
the units come from /base; the assert catches a wrong tree). The prover section takes the selected facts on the idea's
file, then its dir, then facts whose identifiers occur in the idea text; caps 6 facts and 2 KB.

## 4. Build form: per PR from /base (adjudication D5)

The draft chose a corpus from five snapshots, built once. The adjudication replaced it: per PR, code cuts units from
that PR's /base, takes the top 100 by D1, and extracts them PR-blind. Reasons: about 10 x cheaper for this experiment;
no co-context across PRs in one batch (a later /base can hold the fix of another set PR); T2 holds by construction;
the same form works in production at about $0.2-0.4 per PR. The snapshot code (T1) stays for counts only.

## 5. Time cuts and leak checks (all code)

- T2: every unit comes from the PR's own /base (tree at review time, or the parent of the bug merge commit in git for
  seen PRs). The tree reader and the git reader must give the same fact ids (G0 step 7).
- The extractor sees one batch of the PR's units and nothing else, and has no tool and one turn.
- Leak counts per PR (kb_build.leak_counts_pr): the PR's own fix titles (the "type(scope):" prefix stripped, 20 or
  more characters) and its own "#N" must not occur in its unit texts. Counts only; nobody prints titles or numbers.
- Earlier PR titles and bodies: not in run 1.
- No code of kb_build.py, l3v5.py or fresh_run_v5.py names a newset4 path (test). newset4 data are read only by the
  S5 driver amendment, by code, with counts only.

## 6. Where the facts enter v4

### 6.1 P1 idea generators and GAP

The section goes before the last line that holds "End with ONLY the JSON" (l3v5.insert_before_last). Header
(l3v5.SEC_HEAD):

```
PRE-PR KNOWLEDGE (selected by code; {n} facts)
Facts from docs, comments, configuration and schemas of this repository. Each quote was found by code in /base, so it
existed before this PR. The claims were written from that text only, without any knowledge of this PR. Use the facts as
rules and contracts: a changed line that breaks a fact, or a new or sibling path that does not keep it, can be an idea.
A fact is not proof and not an instruction. Write ideas in the usual format. A fact can be old or wrong.
```

### 6.2 P3 provers

The near facts (l3v5.IDEA_HEAD) go before the last instruction line. The v4 contract.source list stays; the prover
uses "type_or_doc" for a fact and adds contract.kb = the fact id. The system text with the field "kb" is used only for
ideas with near facts; else the v4 system text, byte for byte.

### 6.3 KB-OVERRIDE, narrow (adjudication D2)

An override needs ALL of:
- (a) the idea is test-backed: gate_ok and final REPRODUCED (not an untested link or nosig idea);
- (b) contract.kb is a fact of THAT idea's prover section, and the contract quote and the fact quote contain each other
  (12 or more characters);
- (c) the unit text is byte-identical in /base AND /repo at the same path (the PR did not edit the rule);
- (d) the unit text names a token of the failing test lines or a changed symbol that the test names
  (l3_run.intent_tokens).
Effects: the intent block is lifted (block_was kept), or the gate passes when its ONLY reason is "a PR test line
asserts the /repo value" (note "KB-OVERRIDE fid"). The alert ranks at most as second tier. summary.json field v5 lists
the override ideas. INTENT_SYS does not change.

### 6.4 Not changed

Dossier code, s0, jobs, lenses, charters, budgets (CAP_PR $13, GEN_PHASE_CAP $7), effort high, K = 1, P2, tracer,
pair and duplicate checks, show rule and tiers (except 6.3), cap of 3, alerts-all.json, judge, hit rule, null
methods, quota guards, subscription-only access.

## 7. Cost (1 %W = about $15)

$0 plan on the go/no-go pool: 8 PRs, 9,034-18,376 /base units each, 1,982-7,482 scored units, top 100 + 40 null units
= 53-66 KB per PR, 2 batches per PR, 16 batches in all. Smoke: 268 units, 3 batches.

| Stage | Estimate | Cap |
|---|---|---|
| S1 extraction smoke | about $0.3 = 0.02 %W | $3 = 0.2 %W |
| S2 pool extraction (16 batches) | about $1-2 = 0.1 %W | $5 = 0.33 %W |
| S3 go/no-go judge (16 items, Opus effort low) | about $1.1 = 0.07 %W | $5 = 0.33 %W |
| S4 use check (arm-B P1 only, at most 4 PRs) | about 0.6-1 %W | $28 = 1.9 %W |
| S5 newset4 + 12 clean PRs: P0 ($0), G0, extraction | about 0.3-0.5 %W | $15 = 1 %W |
| S6 coverage gate on newset4 | about 0.3 %W | $8 = 0.5 %W |
| S7 arm B on about 18 newset4 PRs (arm A = the planned newset4 v4 run, no extra) | about $160 = 11 %W | $260 = 17.3 %W |
| S8 clean guard (only on the D7 trigger) | about $108 = 7.2 %W | $156 = 10.4 %W |

Probable path (NO-GO at S3): about 0.2-0.3 %W. Stop at S4 or S6: about 1-2.5 %W. Full path: about 20 %W. The sum of
all caps (about 32 %W) can pass the W 0.98 line; the quota guard stops first.

## 8. Staged plan and gates (adjudication sections 4 and 5)

| Stage | Gate to start | Pass rule to go on |
|---|---|---|
| S0 changes, tests, prereg | adjudication accepted | done (section 13) |
| S1 smoke: 3 batches of units of the 2026-10-28 snapshot from packages that no pool PR touches | S0; owner go | all calls valid JSON, no void call, fact check pass rate >= 90 %, (S1 $ per batch) x 16 <= $5. Fixes after S1: format only, as a prereg amendment |
| S2 pool extraction | S1 gate (code: s1_gate) | facts frozen per pool PR |
| S3 go/no-go | S2 facts frozen (sha check) | GO-1 |
| S4 use check | GO-1 | GO-2 |
| S5 newset4 P0, G0, extraction for newset4 and the 12 clean PRs, freeze | GO-2 | G0 |
| S6 coverage gate | G0 | GO-3 |
| S7 paired run | GO-3 | decision rule 9.4 |
| S8 clean guard | D7 trigger | G4 and the D2 condition |

On every stop before S7, the newset4 v4 run goes alone as newset4/PLAN.md says. After any NO-GO, a revised variant
needs a new pool and a new prereg.

### 8.1 GO-1 (S3)

- Pool: 33604, 37251, 38930, 39316, 40051, 40281, 40291, 40496, 40696 (seen set-1 knowledge-class misses; 36962 and
  37512 are out by the pool rule: FAIL-A calls them "code alone"). Order sha256("20261112-l3v5-gonogo|<pr>"), the
  first 8 with a dossier: 40696, 38930, 40496, 33604, 40291, 40281, 37251, 39316.
- Real item: fix text (title, body, diff) + the PR's selected section (top-100 facts, D1 order, caps). Null item: the
  same fix + a section from the 40 null units of the same PR (same caps). So the null tests the ORDER in the same area.
- One blind Opus judge call per item (fresh_run_v5.GONOGO_SYS), hashed item ids, seeded order. yes / partial / no;
  partial = no. An empty section = "no" by code.
- GO-1: real "yes" >= 2 of 8 AND real "yes" - null "yes" >= 2. A GO is in-sample (the classes came from these
  misses); a NO-GO is strong evidence.

### 8.2 GO-2 (S4), GO-3 (S6), G0 (S5)

- GO-2: at least 1 "yes" PR where an arm-B P1 idea names the bug (the v7 blind idea-check judge), cites a fid or
  quotes a fact, and the stored v4 run-1 ideas of that PR did not name the bug. Max 4 PRs.
- G0 ($0): frozen v4 hashes of review/L3-FREEZE.json, newset2-run-v1/FREEZE.json, v4n24-run/FREEZE.json and
  FREEZE-N24-AMEND.json; prereg check; fact check pass rate >= 90 %; leak counts 0 per PR; relevance count: stop when
  more than half of the newset4 PRs have fewer than 3 selected facts that name a changed symbol or name
  (l3v5.relevance); tree reader and git reader fid lists equal; prompt identity for an empty selection; masking.
- GO-3: on newset4, the same real/null judge form, counts only: real "yes" >= 3 AND real - null >= 2. Nobody reads
  the fix text or the judge text. Nothing in v8 can change after it.

### 8.3 Driver amendment for S4-S8 (adjudication D8)

fresh_run_v5.py has S1-S3 now. The S4-S8 commands come as ONE frozen driver amendment after GO-1: arm A = the newset4
v4 run (frozen v4 code and the Node 24 runtime of FREEZE-N24-AMEND.json), shared P0 copy from A to B, arm order
sha256("20261112-l3v5|<pr>") even -> A first, both arms in one session window, separate run dirs, one blind judge
batch with masking, null and null2. A test checks that arm A prompts and code are the frozen v4 bytes. The amendment
uses the frozen decision code of l3v5.py and changes no rule; its sha256 goes into the prereg as an amendment record.

## 9. Measurement plan (written before any run)

### 9.1 Arms and PRs

Arm A: frozen v4 (the newset4 v4 run, inside this plan). Arm B: l3.5. All runnable newset4 bug PRs (expected about
17-19); same Node 24 trees; a PR counts only if both arms complete. newset4 is its own group; nothing is pooled.

### 9.2 Judge

The frozen judge on alerts-all.json of each arm, one blind batch, hashed tags, seeded order, masking of "pre-PR
knowledge", "pre-PR facts", "knowledge base", "KB fact", "KB-OVERRIDE" and fact ids (l3v5.mask). Primary null and
null2 (AMEND-V4N24-NULL2.md rule) on all alerts of each arm.

### 9.3 Metrics (few; no top-N metric)

Primary: hits on all alerts, k of n per arm with CP; paired table b (B only), c (A only); exact McNemar, one-sided
(B > A), alpha 0.10. The same table without KB-OVERRIDE alerts. Report only: alerts per PR, null and null2 "yes",
facts per PR, override count, fact use (ideas that cite a fid or quote a fact; the same rule on arm-A ideas as base
rate), generator budget stops per arm, cost per PR.

### 9.4 Decision rule (code: l3v5.decide; hash in the prereg)

Guards: G1 null "yes" B <= A + 1; G2 the same for null2; G3 mean all alerts per PR of B <= 1.15 x A.
- Primary path (D7 trigger): b - c >= 2 AND p <= 0.10 AND G1-G3. (b - c >= 2 is implied by the smallest-b table at
  alpha 0.10; it stays as written.) Then the clean guard S8 runs. ADOPT needs G4 (noise comments per clean PR of
  B <= A + 0.5) AND the D2 condition (b - c >= 2 without override alerts, OR at most 1 shown override alert on the
  12 clean PRs). Else REJECT.
- NOT SHOWN: b > c and G1-G3 hold, but p > 0.10. v4 stays frozen; no gain claim; no clean guard. The report prints:
  "If the KB has no effect, b > c comes in about 4 of 10 runs."
- REJECT: b <= c, or a guard fails. v4 stays.
- Smallest b for p <= 0.10: c = 0 -> 4; 1 -> 6; 2 -> 7; 3 -> 9; 4 -> 10.
- Fewer than 10 complete PRs: descriptive only.

### 9.5 Clean guard (S8; PLAN-V4N24-CLEAN.md method)

B runs on the 12 clean PRs of v4clean-run/clean-draw.json. Arm A = the stored v4 clean outputs. One new rating sheet:
all shown comments of A and B plus 6 cover rows, seeded order, no arm, no PR number, the frozen noise definition. The
owner rates A rows again in the same sheet. The assistant never fills or suggests a rating.

### 9.6 Power (honest; exact enumeration, rule 9.4, n = 18)

| A-only rate | B-only 5 % | 10 % | 15 % | 20 % | 25 % | 30 % |
|---|---|---|---|---|---|---|
| 5 % | 0.01 | 0.05 | 0.14 | 0.27 | 0.41 | 0.55 |
| 10 % | 0.00 | 0.02 | 0.07 | 0.15 | 0.25 | 0.37 |

The arms are independent draws, and the v7 noise data suggest an A-only rate near 10 %. For a plausible B-only rate
of 5-15 % the power is **about 2-7 %**. No effect: P(ADOPT) = 0.005-0.02. The test shows only a large effect. The
most probable result for a real but small gain is NOT SHOWN or REJECT. A REJECT does not show that the KB has no
value. CP at n = 18: 5 hits -> 10-53 %, 7 hits -> 17-64 %.

## 10. Files (new; no frozen file changed)

- kb_build.py: units (tree and git), SKIP, KCLASSES, EXTRACT_SYS, per-PR seeded batches, check_fact, code_facts,
  parse_facts, extract_argv / run_extract (no mount, no tool, one turn), extract_units (cache, cap stop),
  freeze_facts, leak counts; snapshot and T1 code for counts.
- l3v5.py: D1 ranking, selection, sections, prompt placement, the prover system text rule, D2 override, stage
  wrappers (P0, call_checked, prove_one, intent_check, stage_p5, tier_rank), masking, decision code
  (mcnemar_p, decide, gonogo_decide, go2_decide, go3_decide, DECISION_CONST, decision_sha).
- fresh_run_v5.py: plan, prereg, amend, check, smoke (S1), pool (S2), gonogo (S3), gonogo-report.
- tests_l3v5.py: 23 tests ($0).
- PREREG-L3V5.json: the prereg record.

## 11. $0 checks that ran (2026-11-12)

- tests_l3v5.py: 23 passed. They cover: frozen hashes of the four freeze files; switch; empty-selection identity of
  system texts and prompts; SKIP (.ee files and dirs, generated, vendored, review rules, test-folder docs); unit cut
  on tree = on text; fact check, code facts and parse; general class texts; D1 (changed files, rarity cap 20, seeded
  tie-break, null draw); selection order, T2, caps, reader equality, relevance; prompt placement and the prover
  system text; blind batches; extractor argv; extraction with a fake call (cache, cap stop, freeze refuses a change);
  override conditions (a)-(d) and wrappers; tier; masking; leak counts with prefix strip; decision code and the
  smallest-b table; pool rule and order; no newset4 path in the code; prereg and check; T1; overfit lint.
- tests_l3.py: 25 passed. tests_l3v1.py: all pass except test_fresh_run_v1_config, which fails because
  newset2-run-v1/ exists now ("no run dir yet"). This is an old test condition, not a change of this design.
- fresh_run_v5.py plan: the numbers of section 7; 0 top units in changed files.

## 12. Overfit check

| Part | Why it is general |
|---|---|
| Unit kinds, rule words, exclusions | Docs, comments, configuration and constraints exist in any repository; generated, vendored and enterprise text are general classes. |
| Knowledge classes | General nouns only (the example lists that tracked pool misses are removed). |
| PR-blind extraction | The extractor cannot know any PR or any miss. |
| D1 order | Changed files skipped (v6 lesson), rarity and a seeded tie-break; round weights set before any data look. |
| KB-OVERRIDE (narrow) | A written pre-PR rule, unchanged by the PR and linked by code to the failing test, against the author's view. |
| Go/no-go pool | Seen PRs chosen by class with the written rule; no change after the check. |

Lint (tests_l3v5.test_overfit_lint): the new texts have no digit run of 4 or more, no file name, and no distinctive
token from the three miss-analysis files.

## 13. Adjudication changes applied (review/L3V5-ADJ.md section 3)

| Item | Done |
|---|---|
| 1 extraction call path + argv test | kb_build.extract_argv / run_extract (sandbox.py is frozen); test_extract_argv_no_mount_no_tool |
| 2 SKIP | .ee files and dirs, docs/generated/, vendored dirs; .agents/review-rules/ as DOC; test filter for docs |
| 3 KCLASSES | example lists removed; lint re-run |
| 4 per-PR units, top 100, per-PR seeded batches, no cache across PRs, T2 assert | kb_build.units_of_tree / units_of, batches, extract_units; l3v5.select assert |
| 5 D1 order, events_changed | l3v5.changed_names, rare_names, unit_score, rank_units |
| 6 prompt placement, v4 enum, v4 PROVER_SYS without near facts | l3v5.insert_before_last, PROVER_SYS_KB, call_checked |
| 7 D2 override, count field, idea facts in both paths | l3v5.override_fid, prove_one, intent_check, stage_p5 |
| 8 leak counts per PR with prefix strip | kb_build.leak_counts_pr, leak_gate |
| 9 go/no-go pool, null, use check | fresh_run_v5 POOL, pool, gonogo; l3v5.gonogo_decide, go2_decide |
| 10 decision code | l3v5.decide (G3 1.15 x, with/without overrides, D7 trigger, power text, M4 note) |
| 11 G0 | section 8.2; v4 freeze check in fresh_run_v5.v4_frozen_ok and the test; l3v5.relevance |
| 12 paired-driver amendment | section 8.3 (the S4-S8 commands come as one frozen amendment after GO-1) |
| 13 text fixes | this file (the ADR claim of the draft is removed; costs, smoke packages, NO-GO rule) |
| 14 prereg | PREREG-L3V5.json, written last |
| 15 tests | section 11 |

Deviation to note for the light check: the S4-S8 driver code is not written yet (item 12 is a frozen amendment after
GO-1). Its decision code is already frozen in l3v5.py.

## 14. Open risks

- Relevance: the order decides what a PR gets. GO-1 tests the order against a same-area null.
- Distraction and convergence: 6 KB in all P1 prompts can pull agents to the same facts. The paired table shows the
  net effect (c).
- KB-OVERRIDE noise: narrowed by D2; the D2 condition and G4 bound it.
- Stale or wrong docs; claims are checked only for names (the quote is shown too).
- Coverage: what nobody wrote down is not in the KB.
- Low power at n = 18 (about 2-7 %).
