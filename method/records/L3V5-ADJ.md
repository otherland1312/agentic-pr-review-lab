# L3V5 adjudication (reviewer v8 = l3.5 draft)

Date 2026-11-12. Role: external adjudicator. Inputs: DESIGN-L3V5.md, kb_build.py, l3v5.py, tests_l3v5.py,
review/L3V5-PRIMED.md, review/L3V5-UNPRIMED.md, sandbox.py, review/NEWSET-PATTERNS-FAIL-A.md (seen set 1).
No paid call, no agent. No forbidden path opened. No newset4 data file opened.

Short names: KB = knowledge base. %W = percent of the weekly limit (1 %W = about $15). P1 = idea generators and GAP.
P3 = provers. unit = a cut piece of repository text. fact = a rule that the extractor takes from a unit.

## 0. $0 checks that settle disputes

| Check | Result | Effect |
|---|---|---|
| sandbox.run_agent mounts and tools | It always copies `{MX}{pr}/repo` and `/base` into the container and gives Read, Grep, Glob, Bash, Write (sandbox.py:17, 146-152, 160-170). | Unprimed B2 is true. A separate call path is needed. |
| kb_build.SKIP and enterprise code | SKIP has `\.ee\.`. It does not match a directory such as `ai-workflow-builder.ee/`. | Owner rule: widen SKIP. Unprimed S5 (include *.ee.*) is rejected. |
| Primed "subset build = same batches as full build" | With seeded batch order (primed S5), 1,200 units hit about 375 of 394 batches; 800 units hit about 342 (exact expectation). | A subset of the full-build batches saves almost nothing. The two primed fixes cannot both hold. Decided in D5. |
| Go/no-go pool rule | FAIL-A summary (line 104): "from code alone, l3 could find ... 36962, 39465, 37512". | 36962 AND 37512 break the pool rule "knowledge class". Both go out (unprimed found only 36962). |

## 1. Rulings per finding

### Primed review

| ID | Ruling | Reason |
|---|---|---|
| B1 freeze selection code before newset4 look | ACCEPT | A stop rule after a newset4 look without frozen code invites a change on test data. |
| B2 override needs the rule text also in /repo | ACCEPT | A rule that the PR edits on purpose must not override the author. Part of D2. |
| S1 power is about 2-7 % | ACCEPT | The draft itself calls A-only 10 % more probable; the recompute agrees. |
| S2 clean guard not on NOT SHOWN | ACCEPT | It cannot change a decision there. |
| S3 no score for units in changed files; seeded tie-break | ACCEPT | Follows the v6 lesson (agents already read these files). Part of D1. |
| S4 keep the v4 contract.source enum; add only contract.kb | ACCEPT | Keeps the v4 C3 path and the "one change" claim. |
| S5 batch co-context | MODIFY | Real channel, but the fix changes with D5: batches hold units of ONE PR only, no cache across PRs. |
| S6 smoke off-pool, format fixes only; same-PR null; real - null >= 2 | ACCEPT | Removes a tuning path and tests the ORDER, not only the area. Part of D4. |
| S7 G3 1.15 x; report with and without overrides | ACCEPT | Hits count on all alerts; extra volume must not make the win. |
| S8 build cost check from smoke | MODIFY | Keep the rule, apply it to the smaller per-PR extraction of D5. |
| S9 caps vs stop line | ACCEPT | State that the quota guard W 0.98 stops first; caps in section 4. |
| M1 PROVER_SYS not byte-identical | ACCEPT | Use v4 PROVER_SYS when the idea has no near facts; test the system text. |
| M2 section after the last output line | ACCEPT | Insert before the last instruction line. |
| M3 tie-break by class and path | ACCEPT | Seeded hash after score. |
| M4 LG2 prefix strip | ACCEPT | $0, makes the leak count real. |
| M5 tree_reader vs git_reader fid lists equal | ACCEPT | Catches a silent drop of DOC units. |
| M6 intent override uses all PR facts | ACCEPT | Use the idea's own prover facts. Part of D2. |
| M7 generator cap hits per arm | ACCEPT | Report only, $0. |
| Staged plan, step 1 (subset of full-build batches) | REJECT | $0 check: seeded batches make the subset nearly the full build. Replaced by D5. |
| Staged plan, step 4 (coverage check on newset4) | MODIFY | Keep, but run it BEFORE the paired run, so both arms stay in one session window. Part of D6. |

### Unprimed review

| ID | Ruling | Reason |
|---|---|---|
| B1 order ignores changed file; class/path tie-break; no rarity | MODIFY | Accept rarity weight and removal of class/path tie-break. Reject "+6 same file" (conflicts with v6 lesson; D1). |
| B1 tie-break by line distance to hunks | REJECT | Changed files get no score (D1), so the distance has no meaning for the rest. |
| B2 extractor sandbox does not exist | ACCEPT | Confirmed in sandbox.py. Design in D3. |
| S1 override needs a code link to the failure; gate_ok only; idea facts; separate count | ACCEPT | Part of D2. |
| S2 PROVER_SYS identity | ACCEPT | Same as primed M1. |
| S3 section after last output line | ACCEPT | Same as primed M2. |
| S4 use check | MODIFY | Accept, with a cap of 4 PRs and a v4 base rate (D4). |
| S4 class texts echo pool misses | MODIFY | Remove the example lists from the class texts (general nouns only); still label a GO "in-sample". |
| S4 pool rule broken by 36962 | MODIFY | Remove 36962 AND 37512 (both "code alone" in FAIL-A line 104). |
| S5 include *.ee.* files | REJECT | Owner rule: never touch or include *.ee.* files. Also widen SKIP to `.ee/` dirs. |
| S5 include .agents/review-rules/ | ACCEPT | They are written repository rules, the KB target; the dossier lists at most 10 paths, a list is not a read. No transcript count needed. |
| S6 clean guard only on ADOPT path | ACCEPT | Same as primed S2. |
| S7 G0 stop rule cannot trigger | ACCEPT | Use a relevance count (facts that name a changed symbol). |
| S8 selected-unit build; drop docs/generated and vendored libs | ACCEPT | About 10 x cheaper; general exclusion classes (generated text, third-party code). Form in D5. |
| S9 one paired-driver amendment; N24 freeze files in G0 and test | ACCEPT | Arm A must be the frozen newset4 v4 runtime. |
| M1 ADR claim wrong | ACCEPT | Text fix (moot after D5, but the record must be true). |
| M2 events_changed unused | ACCEPT | Use it or fix the docstring. |
| M3 doc_units test filter | ACCEPT | Same filter as RULE units. |
| M4 redundant "b - c >= 2" | ACCEPT | Keep the rule, note that the smallest-b table implies it. |

## 2. Decisions on the conflicts

- D1 Selection order. Units in the changed files of the PR get no score (agents read them). Name weight +4 per
  name (max 2) only for a name that 20 or fewer /base units contain (rarity). Dir +3, parent +2, package +1 as before.
  Order: score, then seeded hash sha256("20261112-l3v5-ord|<pr>|<fid>"). No class or path in the key.
- D2 KB-OVERRIDE: NARROW, not drop. An override needs ALL of: (a) gate_ok idea (not "untested" link or nosig);
  (b) the fact is in that idea's prover section; (c) the unit text is byte-identical in /base AND /repo at the same
  path (the PR did not edit the rule); (d) the unit text names a token of the failing test lines or a changed symbol
  that the test names (l3_run.intent_tokens). Count override alerts apart. ADOPT also needs b - c >= 2 without
  override alerts, OR at most 1 shown override alert on the 12 clean PRs. Reason to keep: it is the only path for
  "the stated intent is wrong", a general bug class; the narrowing removes the designed false alert.
- D3 Extractor sandbox. A new function (for example sandbox.run_extract) with: no /repo, /base or /pr mount (empty
  scratch only), `--tools ""` or no tools, max_turns 1, the same proxy and subscription path. A $0 test asserts the
  argv: no `-v` for repo, base or pr, and an empty tool list. Its sha goes into the prereg file.
- D4 Go/no-go rule and null. See section 5.
- D5 Build form: per-PR selected units, no frozen global corpus for run 1. For each PR, code cuts units from that
  PR's /base (so T2 holds by construction; keep T2 as an assert), scores them (D1), takes the top 100 units, and
  extracts them PR-blind (no PR id, no diff, no title) in batches that hold units of this PR only, seeded order, no
  cache across PRs. The facts file of each PR is frozen by sha before any arm-B call. Snapshots and T1 leave the run
  path (keep the code for counts). Reasons: about 10 x cheaper than the full build; no cross-PR co-context (a later
  /base can hold the fix of another set PR); the same form works in production at about $0.2-0.4 per PR.
- D6 Staged build. See section 4. Each paid stage needs the gate before it.
- D7 Clean guard only on the ADOPT path: YES. Trigger: b - c >= 2 and p <= 0.10 and G1-G3 on the bug PRs.
  Arm A of the clean guard = the stored v4 clean outputs, rated again in the same sheet.
- D8 Arm A = the newset4 v4 run: YES, with one frozen paired-driver amendment (shared P0, seeded arm order, same
  session window), both N24 freeze files in G0 step 1 and in the test, and a test that arm A prompts and code are
  the frozen v4 bytes. If a gate before the paired run fails, the newset4 v4 run goes alone as newset4/PLAN.md says.

## 3. Ordered change list for the designer (all $0)

1. sandbox: add the extraction call path of D3 and its argv test.
2. kb_build.SKIP: widen to `\.ee(\.|/)`; add `docs/generated/` and vendored library dirs (for example
   `packages/@n8n/typeorm/`) as general classes "generated" and "vendored"; allow `.agents/review-rules/*.md` as DOC
   units; apply the test-file filter to doc_units.
3. kb_build.KCLASSES: remove the example lists in INVARIANT, CONVENTION, RUNTIME, POLICY; keep general nouns only.
   Re-run the overfit lint.
4. kb_build: per-PR unit cut from /base, top-100 by D1, per-PR batches with seeded order, no cache across PRs
   (D5). Replace the global build command. Keep T2 as an assert.
5. l3v5.select: D1 (no score for changed files, rarity rule for names, seeded tie-break); use events_changed or fix
   its docstring.
6. l3v5 prompts: section before the last instruction line (both P1 and P3); keep the v4 contract.source enum and add
   only contract.kb; use v4 PROVER_SYS when the idea has no near facts. Tests: system text and user text identity.
7. l3v5 override: D2 (a)-(d); override count field; both intent and gate use the idea's prover facts.
8. kb_build.leak_gate: per PR (the PR's own fix title, prefix stripped, and its own "#N" must not be in its units);
   counts only.
9. Go/no-go code: pool without 36962 and 37512; null of section 5; use check of section 5.
10. Decision code: G3 1.15 x; results with and without override alerts; clean guard trigger of D7; power text
    "about 2-7 %"; note on M4.
11. G0: add v4n24-run/FREEZE.json and FREEZE-N24-AMEND.json; step 6 = relevance count (stop if more than half of
    the PRs have fewer than 3 selected facts that name a changed symbol); tree_reader and git_reader fid lists equal.
12. Paired-driver amendment (D8) and fresh_run_v5.py.
13. Text fixes: ADR claim, section 4 cost and option text, section 7 costs, section 8.2 smoke on packages that no
    pool PR touches with format fixes only, "a NO-GO means a revised variant needs a new pool".
14. Prereg file: sha256 of kb_build.py, l3v5.py, the extraction call path, all prompts, the decision code, the seeds
    and all rules of sections 4-5 of this file. Written BEFORE any newset4 P0 count or any paid call. Any change
    after it = a new variant; newset4 is then not valid for it.
15. Re-run tests_l3v5.py and tests_l3v1.py; send the diff to one light check (no full panel needed unless D1-D5 are
    changed).

## 4. Staged plan (gate and cost at each stage)

| Stage | What | Gate to start | Cost estimate (cap) |
|---|---|---|---|
| S0 | Changes 1-15, tests, prereg freeze | adjudication accepted | $0 |
| S1 | Extraction smoke: 3 batches of units from packages that no pool PR touches; format fixes only | S0 done; owner go | about 0.05 %W ($3 cap) |
| S2 | Pool extraction: 8 pool PRs x (top 100 + 40 seeded null units), PR-blind, per-PR batches | S1: JSON valid, fact check >= 90 %, (smoke $ per batch) x planned batches <= cap | about 0.1-0.2 %W ($5 cap) |
| S3 | Go/no-go judge (16 items, blind, seeded order) | S2 facts frozen by sha | about 0.1 %W ($5 cap) |
| S4 | Use check: arm-B P1 only, on at most 4 "yes" PRs | GO-1 (section 5) | about 0.6-1 %W ($28 cap) |
| S5 | newset4 P0 (part of newset4 plan, $0), G0, per-PR extraction for newset4 + 12 clean PRs, freeze | GO-2 | about 0.3-0.5 %W ($15 cap) |
| S6 | Coverage gate on newset4: blind judge, fix diff + frozen section; null as in section 5; counts only | G0 pass (relevance count, LG = 0) | about 0.3 %W ($8 cap) |
| S7 | Paired run A + B on newset4 (A = planned newset4 v4 run, no extra) | GO-3: real "yes" >= 3 AND real - null >= 2 | B about 11 %W ($260 = 17.3 %W cap) |
| S8 | Clean guard: B on 12 clean PRs, one rating sheet with A rated again | D7 trigger | about 7.2 %W ($156 cap) |

- Probable path (NO-GO at S3): about 0.3 %W. Stop at S4 or S6: about 1-2.5 %W. Full path: about 20 %W
  (was 21-24 %W). On every stop before S7, the newset4 v4 run goes alone as planned.
- W: 0.42 now + newset4 0.23-0.26 + this plan up to 0.20 = up to 0.88. The sum of all caps (about 32 %W) can pass
  0.98; the quota guard W 0.98 stops first.
- Time: S1-S4 take about one day and run before the newset4 v4 run starts. They do not delay newset4 by more.

## 5. Go/no-go rule for the first paid step that decides (S3), and the later gates

- Pool: 33604, 37251, 38930, 39316, 40051, 40281, 40291, 40496, 40696 (36962 and 37512 removed by the pool rule).
  Order by sha256("20261112-l3v5-gonogo|<pr>"); the first 8 with a dossier.
- Real item: the fix diff + the PR's selected section (20 facts, 6 KB, D1 order). Null item: the same fix diff +
  a section of up to 20 facts (6 KB) from the 40 seeded units drawn among the PR's scored units (score > 0) outside
  its top 100. So the null tests the ORDER in the same area, not the area alone.
- One blind Opus judge call per item, seeded order, masking as G0 step 9. Answer yes / partial / no. Partial = no.
- GO-1: real "yes" >= 2 of 8 AND (real "yes" - null "yes") >= 2. Else NO-GO: stop, v4 stays, the newset4 v4 run
  goes alone. A GO is in-sample (the classes came from these misses); a NO-GO is strong.
- GO-2 (S4 use check): at least 1 "yes" PR where an arm-B P1 idea (a) names the bug by the same blind idea-check
  judge as v7, (b) cites a fid or quotes a fact ($0 rule), and (c) the stored v4 run-1 ideas of that PR did not
  name the bug.
- GO-3 (S6 coverage on newset4): real "yes" >= 3 AND real - null >= 2 (same null form). Counts only; nobody reads
  the fix text or the judge text. Nothing in v8 can change after it.
- After any NO-GO, a revised variant needs a new pool and a new prereg.
- ADOPT rule (S7-S8) stays as in the draft 9.4, with G3 1.15 x and the D2 override condition.

## 6. Overfit check of this adjudication

- D1 rules (changed files skipped, rarity, seeded tie-break), D2 conditions, D3, D5 and the exclusions name no bug,
  file, product area or fix. They follow general lessons (v6: reviewers already read the changed files) and
  general text classes (generated, vendored, enterprise).
- The class-text change removes words that track pool misses; it adds none.
- The pool change applies the draft's own written rule to the seen analysis; it uses no fix text.
- No *.ee.* item is added. No top-N metric. newset4 is its own group; nothing is pooled.
