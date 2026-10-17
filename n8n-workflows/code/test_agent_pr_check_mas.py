"""Tests for "Agent PR check (MAS)": the evidence Code node, the mas-service (stub mode) and the quota gate. $0, no model call.

    python3 -m unittest -v test_agent_pr_check_mas     # from n8n/code/
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

from test_agent_pr_check import CI, FILES, PR, SEL
from test_code_nodes import HERE

MAS_EXEC = os.environ.get("PROJECT_ROOT", "<PROJECT_ROOT>") + "/research/2026-10-04-phase2/v3/mas-exec"
MARK = 'lines += ["### Model claims'


def evidence(item):
    v1 = (HERE / "evidence_comment.py").read_text()
    source = v1[:v1.index(MARK)] + (HERE / "evidence_mas_tail.py").read_text()
    scope = {}
    exec(compile("def _node(_items):\n" + textwrap.indent(source, "    "), "evidence_mas", "exec"), scope)
    [out] = scope["_node"]([{"json": item}])
    return out["json"]


ALERT_C = {"rank": 1, "cand": "GEN-1-0", "claim": "Null skips the required check", "file": "packages/cli/src/a.ts", "line": 11,
           "score": 75, "families": 2, "verdict": "CONFIRMED_BY_EXECUTION", "confirmed_by_execution": True,
           "rerun": {"ok": True, "kind": "regression"}, "trigger": "t1", "wrong_outcome": "w1"}
ALERT_U = {"rank": 2, "cand": "L-logic-0", "claim": "Second", "file": "packages/cli/src/a.ts", "line": "999-1001", "score": 60,
           "families": 1, "verdict": "UNREFUTED", "confirmed_by_execution": False, "trigger": "t2", "wrong_outcome": "w2"}
ALERT_X = {**ALERT_U, "rank": 3, "cand": "GEN-2-1", "claim": "Third", "line": 11, "verdict": "CONFIRMED_BY_EXECUTION",
           "rerun": {"ok": False, "why": "did not reproduce as a regression"}}
MAS_DONE = {"id": "rev-7-1", "status": "done", "key": "7-abcdef12", "sha": "abcdef1234", "usd": 12.5, "secs": 1800,
            "lenses": ["GEN-1", "GEN-2", "L-contracts", "L-logic"], "n_candidates": 9, "n_unique": 6, "n_alertable": 3,
            "verdict_counts": {"REFUTED": 3, "UNREFUTED": 2, "CONFIRMED_BY_EXECUTION": 1}, "alerts": [ALERT_C, ALERT_U, ALERT_X],
            "unchecked_hunks": 0, "prompt_sha": "p", "run_sha": "r", "capped_agents": [], "quota_start": {"W": 0.5}}


def item(**extra):
    base = {"request": {"pr": 7}, "pr": PR, "files": FILES, "ci_selection": SEL, "ci": CI,
            "trail": {"execution": "42", "startedAt": "2026-10-15T20:00:00.000+02:00"}, "fa": None}
    base.update(extra)
    return base


class EvidenceMas(unittest.TestCase):
    def test_sections_and_measured_marks(self):
        out = evidence(item(mas=MAS_DONE))
        md = out["comment_md"]
        order = [md.index(h) for h in ("**Summary**", "### CI measured (no LLM)", "### Multi-agent review: findings", "#### Reproduction",
                                       "### Not checked", "### Trail")]
        self.assertEqual(order, sorted(order))
        self.assertIn("\"Agent PR check: multi-agent review\"", md)
        self.assertIn("- CI: ❌ CI not clean: 1 of 2 jobs failed: Typecheck", md)
        self.assertIn("- Top finding: Null skips the required check at `packages/cli/src/a.ts:11` (measured)", md)
        self.assertIn("- Cost: review $12.50 (subscription, CLI list price)", md)
        self.assertIn("**Measured (regression):**", md)
        self.assertIn("passes on the base", md)
        self.assertIn("Model claim: a second agent tried to disprove it and did not; no test was run for it.", md)
        self.assertIn("found by 2 independent agents", md)
        self.assertIn("found by 1 independent agent)", md)
        self.assertIn("3 findings pass the alert rule", md)
        self.assertIn("3 disproved", md)
        for raw in ("CONFIRMED_BY_EXECUTION", "UNREFUTED", "REFUTED", "n/a", "None", "MAS", "GEN-", "L-logic", "reviewer families"):
            self.assertNotIn(raw, md)
        self.assertNotIn("STUB", md)
        self.assertIn("Limits: $40 per PR", md)
        self.assertIn("harness re-run did not reproduce it (did not reproduce as a regression)", md)
        self.assertIn("`packages/cli/src/a.ts:999-1001` ⚠️ location not in diff", md)
        self.assertIn("`packages/cli/src/a.ts:11` (score 75", md)
        self.assertIn("Not requested.", md)
        self.assertIn("cost $12.50", md)
        self.assertNotIn("### Model claims (impact reviewer", md)
        s = out["summary"]
        self.assertTrue(s["masAnswered"])
        self.assertEqual((s["masAlerts"], s["masConfirmedByExecution"], s["faReproduced"]), (3, 1, False))
        self.assertEqual(out["file_name"], "pr-7-mas-20261015200000.md")

    def test_new_feature_text_stub_banner_capped_and_skipped(self):
        nf = {**ALERT_C, "rerun": {"ok": True, "kind": "new_feature"}}
        md = evidence(item(mas={**MAS_DONE, "alerts": [nf], "capped_agents": ["refuter-ab"]}))["comment_md"]
        self.assertIn("(new behaviour)", md)
        self.assertNotIn("passes on the base tree", md)
        self.assertIn("Agents stopped by the cost cap or the time limit (their findings are missing or not checked): refuter-ab.", md)
        out = evidence(item(mas={**MAS_DONE, "stub": True}))
        self.assertTrue(out["comment_md"].startswith("> ⚠️ **STUB – not a real run.**"))
        self.assertTrue(out["file_name"].startswith("STUB-pr-7-mas-"))
        out2 = evidence(item(mas={**MAS_DONE, "note": "STUB - not a real run"}))   # stub note alone also gives the banner
        self.assertTrue(out2["summary"]["stub"])
        self.assertIn("– STUB, not a real run", out["comment_md"])
        self.assertTrue(out["summary"]["stub"])
        out = evidence(item(mas={"status": "skipped", "note": "S0 skipped the PR (no reviewable code): no MAS agent ran", "alerts": []}))
        self.assertIn("Note: S0 skipped the PR", out["comment_md"])
        self.assertFalse(out["summary"]["masAnswered"])

    def test_fa_reproduced_is_measured(self):
        fa = {"id": "rep-7-1", "status": "done", "reproduced": True, "test_file": "/repo/packages/cli/src/__tests__/x.test.ts",
              "n_runs": 2, "kind": "regression", "signature": ["Expected: 1"], "oracle_ok": True, "verifier_result": "REPRODUCED",
              "criteria": {"a_reproduced": True, "b_oracle_ok": True}, "tip_run": False, "tip_note": None, "usd": 2.1}
        out = evidence(item(mas=MAS_DONE, fa=fa))
        self.assertIn("**Measured: the reproduction test fails as expected.**", out["comment_md"])
        self.assertIn("That this test checks the finding is a model claim.", out["comment_md"])
        self.assertIn("Checks: reproduced yes, expected behaviour quoted from n8n files yes.", out["comment_md"])
        self.assertIn("reproduction $2.10", out["comment_md"])
        self.assertIn("`Expected: 1`", out["comment_md"])
        self.assertTrue(out["summary"]["faReproduced"])
        fa2 = {**fa, "reproduced": False, "why": "base did not pass"}
        md = evidence(item(mas=MAS_DONE, fa=fa2))["comment_md"]
        self.assertIn("Not reproduced by our harness (base did not pass)", md)
        self.assertIn("(model claim)", md)

    def test_no_mas_answer(self):
        out = evidence(item(mas={"status": "not started", "error": "W 0.80 >= 0.78 (owner rule)"}))
        self.assertIn("No review result: **not started** (W 0.80 >= 0.78 (owner rule))", out["comment_md"])
        self.assertIn("- Cost: no paid model call", out["comment_md"])
        self.assertFalse(out["summary"]["masAnswered"])
        out = evidence(item(mas={"status": "dry-done", "alerts": [], "plan": {"hunks": 2, "lenses": ["GEN-1", "L-logic"]}},
                            request={"pr": 7, "onlyJobs": ["validate"]}))
        self.assertIn("dry run (the service ran without paid agents)", out["comment_md"])
        self.assertIn("2 diff hunks; agents: general, wrong logic", out["comment_md"])
        self.assertIn("- CI: DRY RUN: 2 of 12 CI jobs ran here (onlyJobs).", out["comment_md"])
        self.assertTrue(out["file_name"].startswith("DRY-"))
        self.assertIn("Not requested.", out["comment_md"])
        out = evidence(item(mas={"status": "dry-done", "alerts": []}, request={"pr": 7, "reproduce": True}))
        self.assertIn("Requested, but not started", out["comment_md"])
        out = evidence(item(mas={**MAS_DONE, "alerts": [], "void_by_audit": True, "audit": ["net:curl x"]}))
        self.assertIn("All findings of a flagged run are withheld", out["comment_md"])
        self.assertIn("does not prove that the change is safe", out["comment_md"])

    def test_tail_has_no_imports_and_no_triple_quotes(self):
        source = (HERE / "evidence_mas_tail.py").read_text()
        self.assertNotIn('"""', source)
        self.assertFalse(any(line.lstrip().startswith(("import ", "from ")) for line in source.split("\n")))
        self.assertEqual((HERE / "evidence_comment.py").read_text().count(MARK), 1)


class Gate(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, MAS_EXEC)
        import prcheck_run
        self.P = prcheck_run
        self.orig = prcheck_run.Q.newest

    def tearDown(self):
        self.P.Q.newest = self.orig

    def reading(self, w, age, status="allowed", now=None, reset=None):
        now = time.time() if now is None else now
        self.P.Q.newest = lambda: {"W": w, "H": 0.1, "status": status, "mtime": now - age, "W_resetsAt": reset}
        return now

    def test_operator_w_never_lowers_a_known_w(self):
        now = self.reading(0.85, 13 * 3600, now=self.P.SWITCH + 3600, reset=self.P.SWITCH + 86400)
        ok, why, info = self.P.gate(0.0, now=now)
        self.assertFalse(ok)
        self.assertEqual(info["W"], 0.85)
        now = self.reading(0.85, 13 * 3600, now=self.P.SWITCH + 3600, reset=self.P.SWITCH)   # after the weekly reset
        self.assertTrue(self.P.gate(0.1, now=now)[0])

    def test_env_check(self):
        old = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            os.environ["ANTHROPIC_API_KEY"] = "x"
            with self.assertRaises(SystemExit) as e:
                self.P.env_check()
            self.assertNotIn("x)", str(e.exception.code).replace("(subscription", ""))
        finally:
            os.environ.pop("ANTHROPIC_API_KEY", None)
            if old is not None:
                os.environ["ANTHROPIC_API_KEY"] = old
        self.P.env_check()

    def test_owner_rule_before_and_after_19(self):
        self.reading(self.P.W_AFTER + 0.05, 60, now=self.P.SWITCH)
        self.assertTrue(self.P.gate(None, now=self.P.SWITCH - 10)[0])
        self.assertFalse(self.P.gate(None, now=self.P.SWITCH + 10)[0])
        self.reading(self.P.W_BEFORE, 60, now=self.P.SWITCH)   # the owner sets W_BEFORE (0.88, later 0.93)
        self.assertFalse(self.P.gate(None, now=self.P.SWITCH - 10)[0])

    def test_old_reading_needs_operator_w(self):
        self.reading(0.5, 3600)
        ok, why, _ = self.P.gate(None)
        self.reading(0.5, 3600, now=self.P.SWITCH + 4000, reset=self.P.SWITCH)   # reading before the weekly reset: unknown W
        self.assertFalse(ok)
        self.assertIn("too old", why)
        self.assertTrue(self.P.gate(0.6, now=self.P.SWITCH + 4000)[0])
        self.assertFalse(self.P.gate(0.8, now=self.P.SWITCH + 4000)[0])
        self.assertTrue(self.P.gate(None, running=True, now=self.P.SWITCH + 4000)[0])   # an old reading does not stop a run

    def test_status_and_fresh_max(self):
        self.reading(0.5, 60, "rejected")
        self.assertFalse(self.P.gate(None)[0])
        now = self.reading(0.5, 60)
        self.assertFalse(self.P.gate(min(0.99, self.P.W_BEFORE + 0.01), now=now)[0])   # the higher W counts


class ServiceStub(unittest.TestCase):
    def test_review_and_reproduce_in_stub_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = os.path.join(tmp, "mas.sock")
            p = subprocess.Popen([sys.executable, str(HERE.parent / "mas-service" / "mas_service.py"), "--stub", "--socket", sock,
                                  "--jobs", tmp + "/jobs/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(50):
                    if os.path.exists(sock):
                        break
                    time.sleep(0.1)

                def call(method, path, body=None):
                    c = http.client.HTTPConnection("localhost")
                    c.sock = socket.socket(socket.AF_UNIX)
                    c.sock.connect(sock)
                    c.request(method, path, body=json.dumps(body) if body is not None else None,
                              headers={"content-type": "application/json"})
                    r = c.getresponse()
                    return r.status, json.loads(r.read())
                self.assertEqual(call("POST", "/review", {"pr": "x"})[0], 400)
                self.assertEqual(call("POST", "/review", {"pr": 7, "variant": "l2a"})[0], 400)
                code, b = call("POST", "/review", {"pr": 7, "variant": "l1"})
                self.assertEqual(code, 202)
                code, j = call("GET", f"/review/{b['id']}")
                self.assertEqual((code, j["status"], len(j["alerts"])), (200, "done", 2))
                self.assertTrue(j["alerts"][0]["confirmed_by_execution"])
                code, b = call("POST", "/reproduce", {"pr": 7, "alert_index": 1})
                self.assertEqual(code, 202)
                code, j = call("GET", f"/reproduce/{b['id']}")
                self.assertEqual(code, 200, j)
                self.assertEqual((j["status"], j["reproduced"], j["stub"], j["key"]), ("done", True, True, "7-stub0000"))
                self.assertEqual(call("GET", "/review/nope")[0], 404)
                self.assertTrue(call("GET", "/health")[1]["stub"])
            finally:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    unittest.main()
