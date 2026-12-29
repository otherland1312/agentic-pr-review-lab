# reviewer/: the multi-agent PR reviewer

<p align="center">
<img src="../docs/img/reviewer-flow.svg" width="900" alt="Code collects facts about the PR. In a sandbox, agents write bug ideas and one test per idea. A harness keeps an idea only if its test fails on the PR and passes on the base. A person reads the draft. Nothing is posted to GitHub.">
</p>

Version names (code name in brackets) are mapped in [../method/RESULTS.md](../method/RESULTS.md#version-names).
The current reviewer is **reviewer v4 (l3.1)**: `l3v1.py` patches the frozen reviewer v3 core (`l3_run.py`) in memory.
"History" files belong to older versions or to failed experiments. They stay because results depend on them. The v1 and
v2 files stay in this folder because the current core still imports or hash-checks parts of them. The files of the later experiments
(v5, v6) are in `archive/`. The v7 code is not in this repo.
In file names, `_v1`, `_v2` and `_v3` (for example `fresh_run_v1.py`) are revisions 1, 2 and 3 of reviewer v3, so
reviewer v4, v5 and v6.
Most runners need the research folders that are not in this repo (see [../docs/RUN.md](../docs/RUN.md)).

| File | Role | Version | Status |
|---|---|---|---|
| `l3_run.py` | pipeline core: stages P0-P5, agent calls, cost caps | v3 (l3) | current (frozen core) |
| `l3_dossier.py` | P0 dossier by code: readers and tests of the changed code | v3 | current (frozen) |
| `l3_audit.py`, `sandbox.py`, `api_proxy.py`, `egress_proxy.py`, `prep.sh` | containers without direct network, token swap proxy, allow-list proxy, tree preparation | v1-v3 | current |
| `prompts_l3.py` | agent prompts of v3 | v3 | current (v4 uses them plus `prompts_l3v1.py`) |
| `l3v1.py`, `prompts_l3v1.py` | v4 changes: bug-class spread, INTENT and UI-TEXT lenses, top-3 cap | v4 (l3.1) | current |
| `prcheck_run.py`, `prcheck_l3v1.py` | one live PR run, called by the n8n reviewer service | v1, v4 | current |
| `judge_l3.py`, `judge_step5.py` | frozen hit judge | v3, v4 | current |
| `newset_run.py`, `fresh_run.py`, `fresh_run_v1.py`, `newset_analysis.py` | set runs and analysis: set 1 (v3), set 2 (v4) | v3, v4 | measured |
| `tests_l3.py`, `tests_l3v1.py` | unit tests and overfit checks of the prompt text | v3, v4 | current |
| `base1.py`, `run_v4n4.py`, `tests_base1.py`, `tests_v4n4.py` | the plain-agent baseline (one Opus agent, same sandbox and trees) and the set-4 driver for both arms. Plan: [PLAN-V4N4.md](../method/records/PLAN-V4N4.md). Not the older `single_agent.py` | base1, v4 | measured (set 4) |
| `quota.py` | reads weekly-limit use from transcripts | all | current |
| `ceiling/ceiling.py` | ceiling analysis of set-2 misses | - | measured |
| `archive/l3v2.py`, `archive/prompts_l3v2.py`, `archive/fresh_run_v2.py`, `archive/tests_l3v2.py` | repeated idea runs, effort max, caller and callee context | v5 (l3.2) | history: failed idea check |
| `archive/l3v3.py`, `archive/prompts_l3v3.py`, `archive/fresh_run_v3.py`, `archive/tests_l3v3.py`, `archive/tests_fresh_v3.py` | repo explorer agent and its brief, smoke, go/no-go and planned A/B run | v6 (l3.3) | history: NO-GO |
| `archive/run_w92.py` | runs a frozen v6 or attribution driver with a changed usage stop line (set in memory, frozen files unchanged) | v6 | history |
| `run.py`, `prompts.py`, `prompts_l1.py`, `prompts_l2a.py`, `peer_sites.py`, `detect_hashes.py` | first multi-agent reviewers (mapper, generators, lenses, refuters) | v1 (l1), v2 (l2a) | history: superseded |
| `run_step5.py`, `score_step5.py`, `step5_capraise.py`, `single_agent.py`, `blocks.py`, `eval_sets.py` | step-5 run of v1, v2 and a single-agent baseline | v1, v2 | history: superseded |
| `fa_verify.py`, `fa_oracle.py`, `fa_tip.py`, `fa_items.py`, `prompts_fa.py` | finding check: an agent writes a test for one v1 finding (the reproduce step of the v1 workflow, removed from the workflow on 21 Dec 2026) | v1 | history |
| `eval/` | shared evaluation harness and alert ranking, older baseline reviewers | all | shared |
