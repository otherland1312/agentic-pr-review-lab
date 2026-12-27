"""Tests for the reviewer option "l3.1" of "Agent PR check: multi-agent review": routing (workflow -> mas-service ->
prcheck_run -> prcheck_l3v1), draft layout (test-backed findings first, untested folded), env check, cap. $0, no model call.

    python3 -m unittest -v test_agent_pr_check_l3v1     # from n8n/code/
"""
import http.client
import importlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from test_agent_pr_check_mas import MAS_EXEC, evidence, item
from test_code_nodes import HERE

sys.path.insert(0, MAS_EXEC)
sys.path.insert(0, str(HERE.parent / "mas-service"))

TEST_60 = "\n".join(f"line {i}" for i in range(1, 61))
MAS_L3 = {"id": "rev-7-2", "status": "done", "reviewer": "l3.1", "key": "7-abcdef12", "sha": "abcdef1234", "usd": 8.4, "secs": 2400,
          "n_ideas": 14, "n_alerts_all": 5, "cap_usd": 14.0, "capped_agents": [], "code_sha": "c0de", "prompt_sha": "p",
          "alerts": [{"rank": 1, "iid": "I1", "tier": "T", "state": "SHOWN-T", "file": "packages/cli/src/a.ts", "line": 11,
                      "problem": "When x is null, the call returns 200 instead of 400.", "impact": "user-facing",
                      "test_rel": "packages/cli/src/__tests__/a.test.ts", "test_file": "/repo/packages/cli/src/__tests__/a.test.ts",
                      "test_code": "it('x', () => {\n  expect(f(null)).toBe(400);\n});", "test_lines": 3, "kind": "regression",
                      "replay": "fails on PR, passes on base (2 runs per side)", "signature": ["Expected: 400", "Received: 200"]}],
          "untested": [{"iid": "I2", "tier": "U", "file": "packages/cli/src/a.ts", "line": 20, "problem": "Second idea",
                        "why": "in the top 3, but no tier-T test"},
                       {"iid": "I3", "tier": "R", "file": "packages/cli/src/b.ts", "line": 5, "problem": "Traced idea",
                        "why": "in the top 3, but no tier-T test"},
                       {"iid": "I4", "tier": "T", "file": "packages/cli/src/c.ts", "line": 9, "problem": "Fourth idea",
                        "why": "below the top 3"}]}


class DraftL3v1(unittest.TestCase):
    def test_test_backed_first_untested_folded(self):
        out = evidence(item(mas=MAS_L3, request={"pr": 7, "reproduce": True}))
        md = out["comment_md"]
        order = [md.index(h) for h in ("**Summary**", "### CI measured (no LLM)", "### Test-backed findings (reviewer l3.1)",
                                       "- Test: `packages/cli/src/__tests__/a.test.ts`", "```ts",
                                       "<details>\n<summary>More findings below the top 3 (3)</summary>", "### Not checked", "### Trail")]
        self.assertEqual(order, sorted(order))
        fold = md[md.index("<summary>More findings below the top 3 (3)</summary>"):md.index("### Not checked")]
        self.assertTrue(fold.rstrip().endswith("</details>"))
        self.assertNotIn("Second idea", md[:md.index("<summary>More findings below the top 3")])
        self.assertIn("Result (measured, our harness): fails on PR, passes on base (2 runs per side)", md)
        self.assertIn("     expect(f(null)).toBe(400);", md)
        self.assertIn("- test not fully proven: `packages/cli/src/a.ts:20` Second idea", md)
        self.assertIn("- code trace, no test: `packages/cli/src/b.ts:5`", md)
        self.assertIn("- test fails on PR (below the top 3): `packages/cli/src/c.ts:9`", md)
        self.assertNotIn("#### Reproduction", md)   # the step is removed
        self.assertIn("Limits: $14.0 per PR", md)
        self.assertIn("(measured: test fails on PR, passes on base", md)
        self.assertNotIn("### Multi-agent review: findings", md)
        self.assertNotIn("Reproduction runs only for the top finding", md)
        self.assertEqual((out["summary"]["masAlerts"], out["summary"]["masConfirmedByExecution"]), (1, 1))

    def test_no_tested_finding_and_long_code(self):
        md = evidence(item(mas={**MAS_L3, "alerts": []}))["comment_md"]
        self.assertIn("No finding has a test that fails on the PR.", md)
        self.assertIn("(no tier-T test)", md)
        a = {**MAS_L3["alerts"][0], "test_code": "x\n```\ny", "test_lines": 80}
        md = evidence(item(mas={**MAS_L3, "alerts": [a]}))["comment_md"]
        self.assertIn("````ts", md)   # fence longer than any backtick run in the code
        self.assertIn("(first 40 of 80 lines)", md)

    def test_l1_draft_unchanged(self):
        from test_agent_pr_check_mas import MAS_DONE
        md = evidence(item(mas=MAS_DONE))["comment_md"]
        self.assertIn("### Multi-agent review: findings", md)
        self.assertNotIn("Test-backed findings", md)
        self.assertNotIn("More findings below the top 3", md)


class ResultL3v1(unittest.TestCase):
    def setUp(self):
        import prcheck_l3v1
        self.V = prcheck_l3v1
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = self.V.OUT3
        self.V.OUT3 = self.tmp.name + "/"

    def tearDown(self):
        self.V.OUT3 = self.orig
        self.tmp.cleanup()

    def write(self, rel, obj):
        p = os.path.join(self.tmp.name, "7-abcdef12", rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(obj if isinstance(obj, str) else json.dumps(obj))

    def test_tiers_code_trim_and_merge(self):
        a = lambda iid, line, tr=0, merged=(): {"iid": iid, "file": "packages/cli/src/a.ts", "line": line, "problem": f"p {iid}",
                                                "evidence": "test: ...", "impact": "user-facing", "tier_rank": tr,
                                                "merged_iids": list(merged)}
        self.write("summary.json", {"usd": 7.5, "secs": 100, "n_ideas": 9, "agents": {"GEN": {}, "L-INTENT": {"capped": "usd"}},
                                    "v1": {"n_alerts_all": 5, "n_open_budget": 0}})
        self.write("alerts.json", [a("I1", 10, merged=["I9"]), a("I2", 20, 1), a("I3", 30, 1)])
        self.write("alerts-all.json", [a("I1", 10), a("I2", 20), a("I3", 30), a("I4", 40), a("I9", 11)])
        self.write("p5.json", {"states": {"I1": "SHOWN-T", "I2": "SHOWN-U", "I3": "SHOWN-T", "I4": "SHOWN-T / CAPPED",
                                          "I9": "SHOWN-T / SPOT-MERGED"}})
        ev = lambda role: {"evidence_from": "sonnet", "sonnet": {"role": role, "test_file": "/repo/packages/cli/src/a.test.ts",
                                                                "kind": "regression", "n_runs": 2, "signature": ["Expected: 1"]}}
        self.write("p3.json", {"ideas": {"I1": ev("prover-I1-sonnet"), "I3": ev("prover-I3-sonnet")}})
        self.write("keep/prover-I1-sonnet/tree-diff/repo/packages/cli/src/a.test.ts", TEST_60)
        r = self.V.result("7-abcdef12")
        self.assertEqual((r["status"], r["reviewer"], r["n_tested"], r["cap_usd"]), ("done", "l3.1", 1, 14.0))
        t = r["alerts"][0]
        self.assertEqual((t["iid"], t["test_rel"], t["test_lines"], t["replay"]),
                         ("I1", "packages/cli/src/a.test.ts", 60, "fails on PR, passes on base (2 runs per side)"))
        self.assertEqual(len(t["test_code"].splitlines()), 41)
        self.assertIn("20 more lines", t["test_code"])
        self.assertEqual([u["iid"] for u in r["untested"]], ["I2", "I3", "I4"])   # I3: SHOWN-T ranked down; I9 merged into I1
        self.assertIn("ranked down", r["untested"][1]["why"])
        self.assertEqual(r["untested"][2]["why"], "below the top 3")
        self.assertEqual(r["capped_agents"], ["L-INTENT"])

    def test_failed_and_incomplete(self):
        self.assertEqual(self.V.result("7-abcdef12")["status"], "incomplete")
        self.write("FAILED", "Traceback\nRuntimeError: INFRA 7: prover")
        self.write("agents/GEN.json", {"usage": {"usd": 1.25}})
        r = self.V.result("7-abcdef12")
        self.assertEqual((r["status"], r["usd"]), ("failed", 1.25))
        self.assertIn("INFRA", r["error"])


class GatesL3v1(unittest.TestCase):
    def setUp(self):
        import prcheck_l3v1
        import prcheck_run
        self.V, self.P = prcheck_l3v1, prcheck_run

    def fake(self, spent=0.0, gate=(True, "W 0.50 < 0.78", {"W": 0.5})):
        L = mock.Mock(CAP_PR=13.0, R=mock.Mock(), GO={"on": False})
        L.agent_spent.return_value = spent
        meta = {"pr": "7", "key": "7-abcdef12", "sha": "abcdef12" * 5, "source": "merge-commit", "merge_ref_sha": "x",
                "state": "closed", "merged_at": "2026-10-22T10:00:00Z"}
        return mock.patch.multiple(self.V, install=lambda key: L, plan=lambda L_, key: {"jobs": ["GEN"]}), \
            mock.patch.multiple(self.P, prepare=lambda pr: meta, gate=lambda w: gate), L

    def test_dry_run_starts_no_agent(self):
        a, b, L = self.fake()
        with a, b:
            r = self.V.review("7", go=False)
        self.assertEqual(r["status"], "dry-done")
        L.safe_review.assert_not_called()
        self.assertFalse(L.GO["on"])

    def test_cap_and_quota_refuse(self):
        a, b, L = self.fake(spent=13.2)
        with a, b:
            r = self.V.review("7", go=True)
        self.assertEqual(r["status"], "refused")
        self.assertIn("cap", r["error"])
        a, b, L = self.fake(gate=(False, "W 0.80 >= 0.78 (usage guard)", {}))
        with a, b:
            r = self.V.review("7", go=True)
        self.assertEqual((r["status"], r["error"]), ("refused", "W 0.80 >= 0.78 (usage guard)"))
        L.safe_review.assert_not_called()

    @unittest.skipUnless(os.environ.get("PROJECT_ROOT"), "needs private modules under PROJECT_ROOT (docs/RUN.md)")
    def test_cap_value_is_l3v1_cap_plus_pair_reserve(self):
        code = "import l3v1, l3_run as L; print(L.CAP_PR, L.DUP_RESERVE, L.W_STOP, L.VERSION)"
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        p = subprocess.run([sys.executable, "-c", code], cwd=MAS_EXEC, capture_output=True, text=True, env=env, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr[-500:])
        cap, res, w, ver = p.stdout.split()[-4:]
        self.assertEqual((float(cap) + float(res), float(w), ver), (self.V.CAP_TOTAL, 0.78, "l3.1"))
        self.assertEqual(self.P.W_AFTER, 0.78)

    def test_routing_and_env_check_in_main(self):
        with mock.patch.object(self.V, "review", return_value={"status": "dry-done", "reviewer": "l3.1"}) as rv, \
                mock.patch.object(self.P, "review") as r1, tempfile.TemporaryDirectory() as tmp:
            self.P.main(["review", "7", "--reviewer", "l3.1", "--result", tmp + "/r.json"])
            rv.assert_called_once_with("7", False, None, ticket=(None, None))
            r1.assert_not_called()
            self.P.main(["review", "7", "--reviewer", "l3.1", "--go", "--w-now", "0.5", "--result", tmp + "/r.json"])
            rv.assert_called_with("7", True, 0.5, ticket=(None, None))
            self.P.main(["review", "7", "--reviewer", "l9", "--result", tmp + "/r.json"])
            self.assertIn("unknown", json.load(open(tmp + "/r.json"))["error"])
            self.P.main(["reproduce", "7-abcdef12", "1", "--reviewer", "l3.1", "--result", tmp + "/r.json"])
            self.assertIn("l1 reviewer only", json.load(open(tmp + "/r.json"))["error"])
            with mock.patch.dict(os.environ, {"ANTHROPIC_AUTH_TOKEN": "x"}):
                self.P.main(["review", "7", "--reviewer", "l3.1", "--go", "--result", tmp + "/r.json"])
            j = json.load(open(tmp + "/r.json"))
            self.assertEqual(j["status"], "refused")
            self.assertIn("ANTHROPIC_AUTH_TOKEN", j["error"])
            self.assertEqual(rv.call_count, 2)


class ServiceL3v1(unittest.TestCase):
    def test_worker_command_has_reviewer(self):
        import mas_service as S
        S = importlib.reload(S)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(S.subprocess, "Popen") as popen, mock.patch.object(S.threading, "Thread"):
            popen.return_value.pid = 1
            S.JOBS = tmp + "/"
            S.CFG.update({"paid": True, "stub": False})
            S.start("review", ["7", "--reviewer", "l3.1"], {"pr": "7", "reviewer": "l3.1", "operatorW": 0.5})
            cmd = popen.call_args[0][0]
            self.assertEqual(cmd[2:6], ["review", "7", "--reviewer", "l3.1"])
            self.assertIn("--go", cmd)
            self.assertEqual(cmd[-2:], ["--w-now", "0.5"])

    def test_stub_routes_reviewer(self):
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
                self.assertEqual(call("POST", "/review", {"pr": 7, "reviewer": "l2"})[0], 400)
                code, b = call("POST", "/review", {"pr": 7, "reviewer": "l3.1"})
                self.assertEqual(code, 202)
                code, j = call("GET", f"/review/{b['id']}")
                self.assertEqual((j["status"], j["reviewer"], j["n_tested"], len(j["untested"])), ("done", "l3.1", 1, 3))
                self.assertTrue(j["alerts"][0]["test_code"])
                code, b = call("POST", "/review", {"pr": 8})   # default = v4 (l3.1)
                code, j = call("GET", f"/review/{b['id']}")
                self.assertEqual((j["reviewer"], j["n_tested"]), ("l3.1", 1))
                code, b = call("POST", "/review", {"pr": 9, "reviewer": "v1"})   # public name of l1
                code, j = call("GET", f"/review/{b['id']}")
                self.assertEqual((j["reviewer"], j["alerts"][0]["verdict"]), ("l1", "CONFIRMED_BY_EXECUTION"))
            finally:
                p.terminate()
                p.wait()


class WorkflowL3v1(unittest.TestCase):
    def test_builder_defaults_to_v4_and_has_no_reproduce_step(self):
        src = (HERE.parent / "build_agent_pr_check_mas.py").read_text()
        self.assertIn("reviewer: (typeof b.reviewer === 'string' ? b.reviewer : 'l3.1')", src)
        self.assertIn("reviewer: {REQ}.reviewer || 'l3.1'", src)
        wf = json.loads((HERE.parent / "agent-pr-check-mas.json").read_text())
        self.assertFalse([n["name"] for n in wf["nodes"] if "eproduc" in n["name"] or "/reproduce" in json.dumps(n.get("parameters"))])


if __name__ == "__main__":
    unittest.main()
