"""Unit tests for the Code nodes of the "Agent PR check" workflow.

    python3 -m unittest -v        # from n8n/code/
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from test_code_nodes import HERE, run_node

EXECUTOR = HERE.parent.parent / "process-model" / "executor" / "server.mjs"
RUNNER_IMAGE = "n8n-ci-runner:26.5.1"


def job(name, cmd="", install="pnpm install --frozen-lockfile", build="", workflow="ci-pull-requests.yml", timeout=360):
    steps = [{"kind": "checkout"}, {"kind": "setup", "install": install, "build": build}]
    if cmd:
        steps.append({"kind": "run", "cmd": cmd})
    return {"key": f"{workflow}::{name}", "workflow": workflow, "name": name, "timeoutMinutes": timeout,
            "plan": {"env": {}, "steps": steps}}


PLAN = {
    "sha": "a" * 40,
    "executable": [
        job("Install & Build", build="pnpm build"),
        job("Format check", cmd="pnpm format:check"),
        job("Typecheck", build="pnpm turbo typecheck"),
        job("Lint / Lint (Frontend)", build="pnpm turbo run lint --filter=./packages/frontend/**"),
        job("Lint / Lint (Backend)", build="pnpm turbo run lint"),
        job("Unit tests / Nodes Unit Tests", cmd="pnpm turbo test:changed --filter=n8n-nodes-base"),
        job("Unit tests / CLI Unit Tests (1/2)", cmd="pnpm turbo test:unit:changed --filter=n8n --only -- --shard=1/2"),
        job("Unit tests / Backend Unit Tests", cmd="pnpm turbo test:unit --filter='!n8n'"),
        job("build", cmd='Write-Host "smoke"', workflow="build-windows.yml"),
    ],
    "notLocal": [{"key": "ci-pull-requests.yml::E2E / Shard", "reason": "needs browsers"}],
}


def pick(files, **request):
    [out] = run_node("pick_ci_jobs.py", {"request": {"pr": 1, **request}, "pr": {"number": 1},
                                         "files": [{"filename": f} for f in files], "plan": PLAN})
    return out


class PickCiJobs(unittest.TestCase):
    def test_install_first_then_tests_of_changed_area(self):
        sel = pick(["packages/nodes-base/nodes/X/X.node.ts"], maxJobs=3, budgetMinutes=60)["ci_selection"]
        self.assertEqual([j["name"] for j in sel["jobs"]],
                         ["Install & Build", "Typecheck", "Unit tests / Nodes Unit Tests"])

    def test_every_job_is_run_or_listed_with_a_reason(self):
        sel = pick(["packages/cli/src/a.ts"], maxJobs=4, budgetMinutes=60)["ci_selection"]
        named = {j["key"] for j in sel["jobs"]} | {s["key"] for s in sel["skipped"]}
        self.assertEqual(named, {j["key"] for j in PLAN["executable"]})
        self.assertTrue(all(s["reason"] for s in sel["skipped"]))
        self.assertEqual(sel["plannedTotal"], len(PLAN["executable"]) + 1)
        self.assertEqual(sel["notLocal"], PLAN["notLocal"])

    def test_windows_job_is_never_run(self):
        sel = pick(["packages/cli/src/a.ts"], maxJobs=30, budgetMinutes=240)["ci_selection"]
        self.assertNotIn("build", [j["name"] for j in sel["jobs"]])
        self.assertIn({"key": "build-windows.yml::build", "reason": "needs a Windows runner"},
                      [{"key": s["key"], "reason": s["reason"]} for s in sel["skipped"]])

    def test_budget_and_timeout_cap(self):
        sel = pick(["packages/@n8n/foo/src/a.ts"], maxJobs=30, budgetMinutes=10, jobTimeoutMinutes=15)["ci_selection"]
        self.assertLessEqual(sel["estMinutes"], 10)
        self.assertTrue(all(j["timeoutMinutes"] <= 15 + 3 for j in sel["jobs"]))
        self.assertIn("over the time budget (10 min)", [s["reason"] for s in sel["skipped"]])

    def test_backend_unit_tests_get_priority_for_other_packages(self):
        sel = pick(["packages/@n8n/foo/src/a.ts"], maxJobs=3, budgetMinutes=60)["ci_selection"]
        self.assertEqual([j["name"] for j in sel["jobs"]], ["Install & Build", "Typecheck", "Unit tests / Backend Unit Tests"])

    def test_only_jobs_for_dry_runs(self):
        sel = pick(["a.md"], onlyJobs=["Format check"])["ci_selection"]
        self.assertEqual([j["name"] for j in sel["jobs"]], ["Format check"])

    def test_watchdog_is_first_step_and_executor_limit_is_later(self):
        sel = pick(["packages/cli/src/a.ts"], maxJobs=3, jobTimeoutMinutes=7)["ci_selection"]
        for j in sel["jobs"]:
            first = j["plan"]["steps"][0]
            self.assertEqual(first["kind"], "run")
            self.assertTrue(first["cmd"].startswith("(sleep 420;"))
            self.assertIn("kill -KILL -1) &", first["cmd"])
            self.assertEqual(j["timeoutMinutes"], 10)
        # wait limit covers all job limits: 10 min + 3 x (7 + 3) min, polled every 30 s
        self.assertEqual(sel["maxPolls"], 2 * (10 + 3 * 10))

    def test_toolchain_step_and_env_loading(self):
        sel = pick(["packages/cli/src/a.ts"], maxJobs=3)["ci_selection"]
        for j in sel["jobs"]:
            steps = j["plan"]["steps"]
            self.assertEqual(steps[1]["name"], "toolchain (pinned Node and pnpm)")
            self.assertIn(".github/actions/setup-nodejs/action.yml", steps[1]["cmd"])
            self.assertIn("packageManager", steps[1]["cmd"])
            for st in steps[2:]:
                if st["kind"] == "run":
                    self.assertTrue(st["cmd"].startswith("[ ! -f /tmp/ci-env.sh ] || . /tmp/ci-env.sh\n"))
                if st["kind"] == "setup" and st.get("install"):
                    self.assertTrue(st["install"].startswith("{ [ ! -f /tmp/ci-env.sh ] || . /tmp/ci-env.sh; } && { pnpm install"))
                    self.assertIn("cat /tmp/ci-toolchain-note", st["install"])
            self.assertIn("CI_PREP_EOF", steps[1]["cmd"])  # jobs with a setup step replay the composite prep steps
        validate = pick(["a.md"], onlyJobs=["Format check"])  # has a setup step
        self.assertIn("CI_PREP_EOF", validate["ci_selection"]["jobs"][0]["plan"]["steps"][1]["cmd"])
        plan = {"sha": "a" * 40, "executable": [job("validate", cmd="node x.mjs", install="", workflow="ci-owners-validation.yml")], "notLocal": []}
        plan["executable"][0]["plan"]["steps"] = [{"kind": "checkout"}, {"kind": "run", "cmd": "node x.mjs"}]
        [out] = run_node("pick_ci_jobs.py", {"request": {}, "files": [], "plan": plan})
        cmd = out["ci_selection"]["jobs"][0]["plan"]["steps"][1]["cmd"]
        self.assertNotIn("CI_PREP_EOF", cmd)
        self.assertIn("'ci-owners-validation.yml' ''", cmd)
        # the executor still recognises a filtered install (it skips it after a full install)
        plan = {"sha": "a" * 40, "executable": [job("Format check", install="pnpm install --filter n8n-monorepo")], "notLocal": []}
        [out] = run_node("pick_ci_jobs.py", {"request": {}, "files": [], "plan": plan})
        [setup] = [st for st in out["ci_selection"]["jobs"][0]["plan"]["steps"] if st["kind"] == "setup"]
        self.assertIn("--filter", setup["install"])

    def test_word_match_for_test(self):
        plan = {"sha": "a" * 40, "executable": [job("Other", cmd="pnpm run latest-thing")], "notLocal": []}
        [out] = run_node("pick_ci_jobs.py", {"request": {}, "files": [], "plan": plan})
        self.assertEqual(out["ci_selection"]["selected"][0]["why"], "other job")

    def test_defaults_and_bad_input(self):
        sel = pick(["a.md"], maxJobs="x", budgetMinutes=None)["ci_selection"]
        self.assertEqual(sel["limits"]["maxJobs"], 6)
        self.assertEqual(sel["limits"]["budgetMinutes"], 40)
        self.assertNotIn("plan", pick(["a.md"]))


CI = {"runId": "r1", "status": "done", "results": [
    {"key": "k1", "name": "Install & Build", "status": "passed", "exitCode": 0, "durationMs": 100000},
    {"key": "k2", "name": "Typecheck", "status": "failed", "exitCode": 2, "durationMs": 5000, "logTail": "line1\nerror TS2345 in x.ts"},
]}
FILES = [{"filename": "packages/cli/src/a.ts", "status": "modified", "additions": 2, "deletions": 1,
          "patch": "@@ -10,3 +10,4 @@ class A\n ctx\n-old\n+new1\n+new2\n ctx2"}]
SEL = {"plannedTotal": 12, "selected": [{"key": "k1", "name": "Install & Build", "skippedSteps": 2}, {"key": "k2", "name": "Typecheck"}],
       "skipped": [{"name": "Lint", "reason": "over the job cap (2 jobs)"}], "notLocal": [{"key": "e2e", "reason": "needs browsers"}],
       "limits": {"maxJobs": 2, "budgetMinutes": 40, "jobTimeoutMinutes": 25}}
PR = {"number": 7, "title": "fix: thing", "body": "Body", "url": "https://github.com/n8n-io/n8n/pull/7",
      "headSha": "b" * 40, "author": {"login": "cat-bot", "type": "Bot"}, "labels": [], "additions": 2, "deletions": 1}


class ReviewerInput(unittest.TestCase):
    def test_numbers_new_lines_and_carries_ci(self):
        [out] = run_node("reviewer_input.py", {"pr": PR, "files": FILES, "ci_selection": SEL, "ci": CI})
        req = out["review_request"]
        self.assertIn("   10  ctx", req["prompt"])
        self.assertIn("      -old", req["prompt"])
        self.assertIn("   11 +new1", req["prompt"])
        self.assertIn("   13  ctx2", req["prompt"])
        self.assertIn("- Typecheck: failed (5 s)", req["prompt"])
        self.assertIn("error TS2345", req["prompt"])
        self.assertIn("file:line", req["system"])
        self.assertEqual(req["model"], "claude-opus-5-5")

    def test_long_diff_is_truncated(self):
        big = [{"filename": "a.ts", "patch": "@@ -1,1 +1,1 @@\n" + "+x\n" * 40000}]
        [out] = run_node("reviewer_input.py", {"pr": PR, "files": big, "ci_selection": SEL, "ci": {}})
        self.assertTrue(out["review_input"]["diffTruncated"])
        self.assertIn("Local run status: not run", out["review_request"]["prompt"])


def pin_js():
    cmd = pick(["a.md"])["ci_selection"]["jobs"][0]["plan"]["steps"][1]["cmd"]
    return cmd.split("<<'CI_PIN_EOF'\n", 1)[1].split("\nCI_PIN_EOF", 1)[0]


@unittest.skipUnless(shutil.which("node"), "needs node")
class NodePinSources(unittest.TestCase):
    def pin(self, files, workflow="ci.yml", plan_node="26.5.1"):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                path = os.path.join(tmp, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    f.write(text)
            script = os.path.join(tmp, "pin.mjs")
            with open(script, "w") as f:
                f.write(pin_js())
            r = subprocess.run(["node", script, workflow, plan_node], cwd=tmp, capture_output=True, text=True, check=True)
            return r.stdout.strip().split("|")

    ACTION = ".github/actions/setup-nodejs/action.yml"

    def test_action_input_default_in_any_form_wins(self):
        action = "inputs:\n  node_version:\n    description: x\n    default: 24.18.0 # pinned\nruns:\n  using: composite\n"
        self.assertEqual(self.pin({self.ACTION: action, ".nvmrc": "22.1.0\n"})[0::2],
                         ["24.18.0", ".github/actions/setup-nodejs/action.yml (input default)"])

    def test_nvmrc_node_version_volta_engines_workflow_plan(self):
        self.assertEqual(self.pin({".nvmrc": "v22.1.0\n"})[0::2], ["22.1.0", ".nvmrc"])
        self.assertEqual(self.pin({".node-version": "20.11.1"})[0::2], ["20.11.1", ".node-version"])
        self.assertEqual(self.pin({"package.json": '{"volta": {"node": "22.2.0"}, "packageManager": "pnpm@10.1.0"}'}),
                         ["22.2.0", "10.1.0", "package.json volta.node"])
        self.assertEqual(self.pin({"package.json": '{"engines": {"node": ">=22"}}'})[0::2], ["26.5.1", "CI plan (current workflow files)"])
        self.assertEqual(self.pin({"package.json": '{"engines": {"node": "22.3.0"}}'})[0::2], ["22.3.0", "package.json engines.node"])
        wf = {".github/workflows/ci.yml": "jobs:\n  a:\n    steps:\n      - with:\n          node-version: '22.4.0'\n"}
        self.assertEqual(self.pin(wf)[0::2], ["22.4.0", ".github/workflows/ci.yml"])

    def test_no_pin_anywhere(self):
        self.assertEqual(self.pin({}, plan_node=""), ["", "", "none"])


@unittest.skipUnless(os.environ.get("RUN_DOCKER_TESTS") and shutil.which("docker"), "set RUN_DOCKER_TESTS=1 (needs Docker)")
class CompositePrepInContainer(unittest.TestCase):
    def test_replays_local_steps_before_install(self):
        action = "\n".join([
            "inputs:", "  node-version:", "    default: '26.5.1'", "  install-command:", "    default: 'pnpm install'",
            "runs:", "  using: 'composite'", "  steps:",
            "    - name: Setup", "      uses: some/action@v1",
            "    - name: Needs GitHub", "      if: steps.cache.outputs.cache-hit != 'true'", "      shell: bash", "      run: touch gh-ran",
            "    - name: Only on 26", "      if: ${{ startsWith(inputs.node-version, '26.') }}", "      shell: bash",
            "      env:", "        WANT: ${{ inputs.node-version }}", "      run: |", "        echo \"$WANT\" > prep-ran", "        exit 0",
            "    - name: Only on 24", "      if: startsWith(inputs.node-version, '24.')", "      shell: bash", "      run: touch wrong-ran",
            "    - name: Fails", "      shell: bash", "      run: exit 3",
            "    - name: Install Dependencies", "      env:", "        INSTALL_COMMAND: ${{ inputs.install-command }}",
            "      shell: bash", "      run: touch install-ran",
            "    - name: After install", "      shell: bash", "      run: touch after-ran", ""])
        cmd = pick(["a.md"], onlyJobs=["Format check"])["ci_selection"]["jobs"][0]["plan"]["steps"][1]["cmd"]
        prep = cmd.split("<<'CI_PREP_EOF'\n", 1)[1].split("\nCI_PREP_EOF", 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".github/actions/setup-nodejs"))
            with open(os.path.join(tmp, ".github/actions/setup-nodejs/action.yml"), "w") as f:
                f.write(action)
            with open(os.path.join(tmp, "prep.mjs"), "w") as f:
                f.write(prep)
            os.chmod(tmp, 0o777)
            r = subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", f"{tmp}:/w", "-w", "/w", RUNNER_IMAGE, "bash", "-c",
                                "node prep.mjs 26.5.1 > /tmp/p.sh && bash /tmp/p.sh; ls; chmod -R a+rwX /w"],
                               capture_output=True, text=True, timeout=120)
            out = r.stdout + r.stderr
            ran = os.listdir(tmp)
            content = ""
            if "prep-ran" in ran:
                with open(os.path.join(tmp, "prep-ran")) as f:
                    content = f.read().strip()
        self.assertEqual(content, "26.5.1", out)
        self.assertNotIn("gh-ran", ran)
        self.assertNotIn("wrong-ran", ran)
        self.assertNotIn("install-ran", ran)
        self.assertNotIn("after-ran", ran)
        self.assertIn("::prep:: skipped (needs GitHub context): Needs GitHub", out)
        self.assertIn("::prep:: failed (ignored): Fails", out)


class EvidenceComment(unittest.TestCase):
    def comment(self, **extra):
        item = {"pr": PR, "files": FILES, "ci_selection": SEL, "ci": CI,
                "review_meta": {"model": "claude-opus-5-5", "via": "subscription", "usage": {"in": 2, "cacheWrite": 998, "out": 200, "listUsd": 0.31}},
                "trail": {"execution": "42", "startedAt": "2026-10-14T20:00:00.000+02:00"}}
        item.update(extra)
        [out] = run_node("evidence_comment.py", item)
        return out

    def test_measured_and_claims_are_apart(self):
        risk = {"file": "packages/cli/src/a.ts", "line": 11, "title": "Old rows break", "assumption": "a",
                "trigger": "t", "wrong_outcome": "w", "severity": "major", "confidence": "high"}
        out = self.comment(review={"ci_reading": "Typecheck fails.", "risks": [risk]})
        md = out["comment_md"]
        self.assertLess(md.index("### Measured"), md.index("### Model claims"))
        self.assertIn("| Typecheck | ❌ failed | 5.0 s |", md)
        self.assertIn("| Install & Build | ✅ passed (2 steps skipped) | 1 min 40 s |", md)
        self.assertIn("CI not clean", md)
        self.assertIn("jobs failed: Typecheck", md)
        self.assertIn("**CI plan** (code, no LLM", md)
        self.assertNotIn("location not in diff", md)
        self.assertIn("`packages/cli/src/a.ts:11`", md)
        self.assertIn("Lint: over the job cap (2 jobs)", md)
        self.assertIn("e2e: needs browsers", md)
        self.assertIn("**yes**", md)
        self.assertIn("$0.31", md)
        self.assertIn("tokens in 1000, out 200", md)
        self.assertEqual(out["file_name"], "pr-7-20261014200000.md")
        self.assertEqual(out["summary"]["jobsFailed"], ["Typecheck"])

    def test_no_risks_and_reviewer_error(self):
        md = self.comment(review={"risks": []})["comment_md"]
        self.assertIn("does not prove that the change is safe", md)
        self.assertIn("**no**", md)
        md = self.comment(review=None, review_error="no JSON in the answer")["comment_md"]
        self.assertIn("no usable answer", md)

    def test_timeout_not_reached_and_bad_location(self):
        ci = {"runId": "r1", "status": "running", "unfinished": True, "results": [
            {"key": "k1", "name": "Install & Build", "status": "failed", "exitCode": 137, "durationMs": 60000,
             "logTail": "::watchdog:: job time limit reached (1 min)"}]}
        [rin] = run_node("reviewer_input.py", {"pr": PR, "files": FILES, "ci_selection": SEL, "ci": ci})
        self.assertIn("Install & Build: timed out (not a test failure)", rin["review_request"]["prompt"])
        self.assertIn("not reached (run unfinished or stopped): Typecheck", rin["review_request"]["prompt"])
        risk = {"file": "packages/cli/src/a.ts", "line": 99, "title": "R", "severity": "minor", "confidence": "low"}
        out = self.comment(ci=rin["ci"], review={"risks": [risk]})
        md = out["comment_md"]
        self.assertIn("| Install & Build | ⏱ timed out (2 steps skipped) | 1 min 00 s |", md)
        self.assertIn("**Selected but not reached** (run unfinished or stopped): Typecheck", md)
        self.assertIn("1 of 2 selected jobs finished", md)
        self.assertIn("⚠️ location not in diff", md)
        self.assertFalse(out["summary"]["ciClean"])
        self.assertEqual(out["summary"]["jobsTimedOut"], ["Install & Build"])
        self.assertEqual(out["summary"]["notReached"], ["Typecheck"])

    def test_ci_clean_only_when_all_selected_jobs_passed(self):
        ci = {"runId": "r1", "status": "done", "results": [
            {"key": "k1", "name": "Install & Build", "status": "passed", "exitCode": 0, "durationMs": 1},
            {"key": "k2", "name": "Typecheck", "status": "passed", "exitCode": 0, "durationMs": 1}]}
        [rin] = run_node("reviewer_input.py", {"pr": PR, "files": FILES, "ci_selection": SEL, "ci": ci})
        out = self.comment(ci=rin["ci"], review={"risks": []})
        self.assertTrue(out["summary"]["ciClean"])
        self.assertTrue(out["summary"]["reviewerAnswered"])
        self.assertIn("✅ all selected jobs passed", out["comment_md"])
        out = self.comment(ci={"status": "not run", "results": []}, review=None, review_error="x")
        self.assertFalse(out["summary"]["ciClean"])
        self.assertFalse(out["summary"]["reviewerAnswered"])

    def setup_fail(self, files, seconds=12):
        line = " ELIFECYCLE  Command failed with exit code 1."
        ci = {"runId": "r1", "status": "done", "results": [
            {"key": "k1", "name": "Install & Build", "status": "failed", "exitCode": 1, "durationMs": seconds * 1000, "logTail": "a\n" + line},
            {"key": "k2", "name": "Typecheck", "status": "failed", "exitCode": 1, "durationMs": 11000, "logTail": "b\n" + line + "\n"}]}
        [rin] = run_node("reviewer_input.py", {"pr": PR, "files": files, "ci_selection": SEL, "ci": ci})
        return rin, self.comment(ci=rin["ci"], files=files, review={"risks": []})

    def test_environment_failure_is_not_blamed_on_the_pr(self):
        rin, out = self.setup_fail(FILES)
        self.assertIn("environment failure, not evidence about the PR", rin["review_request"]["prompt"])
        self.assertIn("⚠️ environment failure (not the PR)", out["comment_md"])
        self.assertIn("| Typecheck | ⚠️ failed (environment) |", out["comment_md"])
        self.assertTrue(out["summary"]["envFailure"])
        self.assertFalse(out["summary"]["ciClean"])

    def test_setup_failure_with_dependency_change_points_to_the_pr(self):
        files = FILES + [{"filename": "pnpm-lock.yaml", "patch": None}]
        rin, out = self.setup_fail(files)
        self.assertIn("likely cause", out["comment_md"])
        self.assertFalse(out["summary"]["envFailure"])

    def test_slow_failure_is_a_normal_failure(self):
        rin, out = self.setup_fail(FILES, seconds=300)
        self.assertIsNone(rin["ci"]["setupFailure"])
        self.assertIn("CI not clean", out["comment_md"])

    def test_node_pin_missing_is_shown(self):
        ci = {"runId": "r1", "status": "done", "results": [
            {"key": "k1", "name": "Install & Build", "status": "failed", "exitCode": 1, "durationMs": 250000,
             "logTail": "x\n ELIFECYCLE  Command failed\n::toolchain:: node pin not found in the checkout; used the image's node 26.5.1"}]}
        [rin] = run_node("reviewer_input.py", {"pr": PR, "files": FILES, "ci_selection": SEL, "ci": ci})
        self.assertTrue(rin["ci"]["nodePinMissing"])
        self.assertIn("pins no Node version", rin["review_request"]["prompt"])
        self.assertIn("**Node pin not found**", self.comment(ci=rin["ci"], review={"risks": []})["comment_md"])

    def test_job_script_missing_at_old_commit_is_not_applicable(self):
        ci = {"runId": "r1", "status": "done", "results": [
            {"key": "k1", "name": "Install & Build", "status": "passed", "exitCode": 0, "durationMs": 100000},
            {"key": "k2", "name": "Typecheck", "status": "failed", "exitCode": 1, "durationMs": 1288,
             "logTail": "Error: Cannot find module '/w/.github/scripts/owners/owners.mjs'\n  code: 'MODULE_NOT_FOUND'"}]}
        [rin] = run_node("reviewer_input.py", {"pr": PR, "files": FILES, "ci_selection": SEL, "ci": ci})
        self.assertIn("Typecheck: not applicable", rin["review_request"]["prompt"])
        out = self.comment(ci=rin["ci"], review={"risks": []})
        self.assertIn("➖ not applicable", out["comment_md"])
        self.assertTrue(out["summary"]["ciClean"])
        self.assertEqual(out["summary"]["jobsFailed"], [])

    def test_never_posts(self):
        md = self.comment(review={"risks": []})["comment_md"]
        self.assertTrue(md.startswith("> **Draft only.**"))
        self.assertNotIn("changed files were fetched", md)

    def test_marks_incomplete_file_list(self):
        md = self.comment(review={"risks": []}, pr={**PR, "changedFiles": 150})["comment_md"]
        self.assertIn("Only 1 of 150 changed files were fetched", md)


@unittest.skipUnless(os.environ.get("RUN_DOCKER_TESTS") and shutil.which("docker"), "set RUN_DOCKER_TESTS=1 (needs Docker)")
class WatchdogInContainer(unittest.TestCase):
    """Runs a watchdog job script, built by the executor's own jobScript(), in the runner image (network none)."""

    def test_watchdog_stops_the_job_container(self):
        sel = pick(["packages/cli/src/a.ts"], onlyJobs=["Format check"], jobTimeoutMinutes=1)["ci_selection"]
        [j] = sel["jobs"]
        j["plan"]["steps"][0]["cmd"] = j["plan"]["steps"][0]["cmd"].replace("(sleep 60;", "(sleep 3;")
        j["plan"]["steps"][1:] = [{"kind": "run", "cmd": "sleep 120; echo STEP-ENDED", "env": {}},
                                  {"kind": "run", "cmd": "echo NEXT-STEP", "env": {}}]
        extract = ("const src = require('fs').readFileSync(process.argv[1], 'utf8');"
                   "const m = src.match(/function jobScript[\\s\\S]*?\\n}\\n/);"
                   "const jobScript = eval('(' + m[0] + ')');"
                   "process.stdout.write(jobScript(JSON.parse(process.argv[2]), false));")
        script = subprocess.run(["node", "-e", extract, str(EXECUTOR), json.dumps(j)], capture_output=True, text=True, check=True).stdout
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "job.sh")
            with open(path, "w") as f:
                f.write(script)
            os.chmod(path, 0o644)
            started = time.time()
            r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--cpus", "1", "-v", f"{path}:/job.sh:ro",
                                RUNNER_IMAGE, "bash", "/job.sh"], capture_output=True, text=True, timeout=90)
            took = time.time() - started
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, 137, out)
        self.assertLess(took, 60)
        self.assertIn("::watchdog:: job time limit reached", out)
        self.assertNotIn("STEP-ENDED", out)
        self.assertNotIn("NEXT-STEP", out)


@unittest.skipUnless(os.environ.get("RUN_DOCKER_TESTS") and shutil.which("docker"), "set RUN_DOCKER_TESTS=1 (needs Docker)")
class ToolchainInContainer(unittest.TestCase):
    """On a checkout that pins the image's own versions, the toolchain step changes nothing (and needs no network)."""

    def test_no_op_on_current_checkout(self):
        repo = HERE.parent.parent / "upstream" / "n8n"
        if not (repo / "package.json").exists():
            self.skipTest("no upstream checkout")
        cmd = pick(["a.md"], onlyJobs=["Format check"])["ci_selection"]["jobs"][0]["plan"]["steps"][1]["cmd"]
        r = subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", f"{repo}:/w:ro", RUNNER_IMAGE, "bash", "-e", "-c", cmd],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("pinned by", r.stdout)
        self.assertIn("toolchain: node v", r.stdout)


class RunnerRules(unittest.TestCase):
    def test_no_imports_and_no_triple_quotes(self):
        for name in ("pick_ci_jobs.py", "reviewer_input.py", "evidence_comment.py"):
            source = (HERE / name).read_text()
            self.assertNotIn('"""', source, name)
            self.assertFalse(any(line.lstrip().startswith(("import ", "from ")) for line in source.split("\n")), name)


if __name__ == "__main__":
    unittest.main()
