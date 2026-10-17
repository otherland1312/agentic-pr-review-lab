# Development round v3 (failures/ADJUDICATION-FAILURES.md §3), written and hashed BEFORE the fresh dev run, 2026-10-07

## Changes (exactly these; nothing is edited after the fresh run is seen)
- **Bug fixes** (`judge_v3.py`, `agent_p3.py`):
  - robust JSON extraction (last complete object with "writer" / "final" / "tool");
  - invalid agent output is shown back to the model; forced final answer on the last turn; failed-call cost recorded;
  - raw outputs, quotes and a reason code for every rejected claim are logged;
  - validator: a writer quote may be a removed line that the fix re-adds; quotes under 12 characters are accepted when they
    equal a whole line the fix changes;
  - the test filter covers cypress/, *.cy.ts, e2e/, playwright/; a test-only fix keeps its files;
  - lossless early stop (run 3 only when runs 1 and 2 do not settle `majority_one_high`).
- **Evidence and prompt bundle** (specified once, not iterated):
  - candidate hunks that overlap the fix's files and identifiers are shown first;
  - "exposure trigger" is defined with generic examples only (none from dev or holdout);
  - step "what changed shortly before the fix that made this fail?" is added;
  - `none_of_these` is asked and logged but used in no rule.
- **Rule change:** the agent's medium-confidence answer is accepted when its trigger is validated by code (`cascade_v3.py`).
- **New source:** a trigger hunt for judge picks that are writer-only and > 90 days older than the fix. The agent runs in hunt mode
  with `grep_recent` (all PRs of the 90 days before the fix). Its validated trigger replaces the pick; otherwise the pick stands.
- **Deferred:** release-branch ancestry (8432), the recent-PR text source, a wider judge pool, age-based acceptance (not allowed).

## Fresh run
All 212 dev fixes, judge v3 runs 1–2 (+ run 3 where unsettled), agent v3 on judge abstentions, trigger hunt on qualifying picks.
Labels: the strict developer-named truth. Panel-corrected labels (blind panel) are applied to the baseline and v3 alike, as a second report.

## Gate (pre-registered; versus the v2 baseline on the same labels)
- ≥ +7 R−2W on window86, ≤ 9 wrong on window86, no loss on older-dev.
- The trigger rule must not lose on either set.

**Fallback order if the full package fails:**
1. full
2. `no_rule` (without the agent-medium rule)
3. `no_hunt` (without the trigger hunt)
4. `bugfix_only`

The first variant that passes is frozen. If none passes, the bug fixes alone are frozen.

**Then:** freeze, run the 33-pair holdout once. The holdout gate is unchanged: precision ≥ 0.85, coverage ≥ 0.40, better than strict SZZ and the v1 judge.

## Blind label panel result (2026-10-07; recorded before the fresh run was scored)
- 65 cases (10 wrong, 35 abstentions with a consistent other pick, 20 random right). Two blind panelists (primary-cause agreement 60/65, role agreement 148/175); 5 disagreements adjudicated blind.
- Noted blindness leaks: cases 55 and 59 (`git log` showed the fix titles), case 38 (the fix diff names a candidate's PR).
- Panel vs developer label:
  - right sample: 20/20 agree;
  - wrong: 6 agree with the developer, 4 with the system;
  - abstentions: 25 developer, 8 system, 2 none.
- **Corrections** (`panel/LABEL-CORRECTIONS.json`):
  - replaced where the panel finds the developer-named PR location_only/unrelated: 4 labels;
  - dropped mechanically: 2 labels.
  - Origin sets (developer PR + panel trigger/latent_writer/co_cause) are kept for the secondary origin-set score.
- Strict developer labels remain primary for the gate; corrected labels are reported second, applied to the baseline and v3 alike.

## Fresh dev run result (scored once, 2026-10-07)
| strict labels | window86 R/W/none, R−2W | older-dev R/W/none, R−2W |
|---|---|---|
| v2 baseline | 42/5/39, +32 | 86/5/35, +76 |
| **v3 full** | **51/6/29, +39** | **103/5/18, +93** |
| v3 no_rule | 40/4/42, +32 | 93/4/29, +85 |
| v3 no_hunt | 49/8/29, +33 | 103/5/18, +93 |
| v3 bugfix_only | 38/6/42, +26 | 93/4/29, +85 |

Panel-corrected labels: v2 +34 / +82; v3 full +41 / +102.

- **Gate:** +7 on window86 (met exactly), 6 wrong ≤ 9, older-dev +17, and the medium rule does not lose on either set (full vs no_rule: +7 / +8). **PASSED with the full package; frozen as attribution v3.**
- **Caveat:** the window86 margin is exactly at the threshold.
- Run 3 was needed for 69 of 212 fixes. Agent: 75 abstentions, 11 trigger hunts. 0 unparsed judge answers in runs 1–2.

# FREEZE attribution v3 (2026-10-07)
Code hashes: ROUND-v3.sha256 (unchanged since before the run). Next: the 33-pair holdout, run exactly once, with
`--final-holdout`. Holdout gate (unchanged): precision ≥ 0.85, coverage ≥ 0.40, R−2W better than strict SZZ and the v1 judge on the same fixes.

**Hash check before the holdout:**
- `judge_v3.py`, `agent_p3.py`, `rules.py`, `pool.py`, `pool_p1.py` and `harness.py` match ROUND-v3.sha256.
- `ROUND-v3.md` differs (results appended).
- `cascade_v3.py` differs. After hashing I added the `--corrected` scoring option for the second report. The change is only in its
  `__main__` scoring block; the decision logic (`judge_answers`, `needs_hunt`, `final`) is unchanged.
  This is disclosed as a deviation. The holdout uses the file as is.

# HOLDOUT RESULT (run once, 2026-10-07): PASSED
33 developer-named pairs (fixes 2026-01-01..05-11), never used before. Frozen attribution v3.

| | right | wrong | none | precision (95 % CI) | coverage | R−2W |
|---|---|---|---|---|---|---|
| **attribution v3** | **23** | **1** | 9 | **0.96 (0.80–0.99)** | **0.73** | **+21** |
| v1 judge | 14 | 5 | 14 | 0.74 (0.51–0.88) | 0.58 | +4 |
| strict SZZ | 7 | 9 | 17 | 0.44 (0.23–0.67) | 0.48 | −11 |

- **Gate:** precision ≥ 0.85 ✓, coverage ≥ 0.40 ✓, better than strict SZZ ✓, better than the v1 judge ✓ → **PASS**.
- **v3 answers by stage (right / wrong):** judge 16/0, agent high 1/0, agent medium + validated trigger 5/1, trigger hunt 1/0.
- **Run 3** was needed for 15 of 33 fixes; the agent ran on 16 abstentions and 2 trigger hunts.
- **v1** had SZZ data for 28 of 33 fixes; the other 5 count as none for v1.
- **Caveats:**
  - n = 33 (a guardrail, not proof).
  - The holdout predates the model's training cutoff, but the memorisation probe found ≈ 2 % recall.
  - Labels are developer-named. They were not panel-checked for the holdout.
  - One `cascade_v3.py` scoring-only deviation (see above).
- **Next per plan:** silver run over the unattributed fixes ≤ 2026-08-19, then a blind spot check of silver labels on unnamed fixes before any use.
