"""$0 tests for attr-service: no model call. The frozen judge/agent are replaced by mocks; the frozen cascade
(cascade_v3.final, judge_answers, rules) runs for real on mock result files in a temp folder.

    python3 -m unittest -v        # from n8n/attr-service/
"""
import datetime as dt
import json
import os
import shutil
import tempfile
import time
import unittest

import attr_service as S

C = S.C


def jrow(fix, run, origin, conf="high", role="writer", usd=0.1):
    q = f"+  const value = compute{origin}();" if origin else None
    return {"fix": fix, "run": run, "origin": origin, "confidence": conf, "writer": origin if role == "writer" else None,
            "trigger": origin if role == "trigger" else None, "writer_quote": q, "trigger_quote": q,
            "raw": "1. DEFECT: **the value is computed twice**\n2. ...", "usd": usd}


class MockRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp() + "/"
        self.old = C.HERE
        C.HERE = self.tmp

    def tearDown(self):
        C.HERE = self.old
        shutil.rmtree(self.tmp)

    def run_job(self, judge_rows, agent_row=None, hunt_due=False):
        calls = []

        def judge(fix, quotes, k):
            calls.append(("judge", k))
            return judge_rows[k - 1]

        def agent(fix, quotes, run, hunt_pick=None):
            calls.append(("hunt" if hunt_pick else "agent", hunt_pick))
            return agent_row

        r = S.Runner(judge=judge, agent=agent, needs_hunt=lambda f, a: hunt_due)
        job = {"id": "t1", "fix_pr": "100", "cost_usd": 0.0, "log": []}
        ans = r.run(job, lambda: None)
        return ans, job, calls

    def test_judge_decides_after_two_runs(self):
        ans, job, calls = self.run_job([jrow("100", 1, "90"), jrow("100", 2, "90", "medium")])
        self.assertEqual((ans["origin_pr"], ans["stage"]), ("90", "judge"))
        self.assertEqual(calls, [("judge", 1), ("judge", 2)])           # settled: no run 3, no agent
        self.assertEqual(ans["evidence"]["reason"], "the value is computed twice")
        self.assertIn("compute90", ans["evidence"]["quote"])
        self.assertAlmostEqual(job["cost_usd"], 0.2)

    def test_run3_then_agent_on_abstention(self):
        rows = [jrow("100", 1, "90"), jrow("100", 2, "91"), jrow("100", 3, None)]
        agent = {"fix": "100", "origin": "77", "trigger": "77", "trigger_quote": "-  if (flag) {", "confidence": "high",
                 "usd": 0.5, "tools": 6}
        ans, job, calls = self.run_job(rows, agent)
        self.assertEqual(calls, [("judge", 1), ("judge", 2), ("judge", 3), ("agent", None)])
        self.assertEqual((ans["origin_pr"], ans["stage"], ans["evidence"]["role"]), ("77", "agent", "trigger"))
        self.assertAlmostEqual(job["cost_usd"], 0.8)

    def test_hunt_replaces_old_writer(self):
        hunt = {"fix": "100", "origin": "95", "trigger": "95", "trigger_quote": "+  enabled: true,", "usd": 0.4}
        ans, _, calls = self.run_job([jrow("100", 1, "90"), jrow("100", 2, "90")], hunt, hunt_due=True)
        self.assertEqual(calls[-1], ("hunt", "90"))
        self.assertEqual((ans["origin_pr"], ans["stage"], ans["evidence"]["replaced_writer"]), ("95", "hunt", "90"))

    def test_honest_abstention(self):
        agent = {"fix": "100", "origin": "77", "confidence": "low", "usd": 0.3}
        ans, _, _ = self.run_job([jrow("100", 1, None), jrow("100", 2, None)], agent)
        self.assertIsNone(ans["origin_pr"])
        self.assertEqual(ans["evidence"]["reason"], "no judge run names a PR with a quote that passes the code checks; "
                         "the agent names #77 at confidence low; not accepted (needs high, or medium with a validated trigger)")

    def test_agreement_without_high_is_named(self):
        rows = [jrow("100", 1, "90", "medium"), jrow("100", 2, "90", "medium"), jrow("100", 3, "90", "low")]  # not settled: run 3
        ans, _, calls = self.run_job(rows, {"fix": "100", "origin": None, "usd": 0.2})
        self.assertEqual(calls[-1], ("agent", None))
        self.assertEqual(ans["evidence"]["reason"], "the judge runs agree on #90, but no agreeing run has high confidence; "
                         "the agent found no supported cause")

    def test_failed_model_call_is_an_error_not_an_abstention(self):
        with self.assertRaises(RuntimeError):
            self.run_job([{"fix": "100", "origin": None, "note": "unparsed", "usd": 0}, jrow("100", 2, None)])

    def test_skipped_by_cost_cap_is_named(self):
        old = dict(S.RESERVE)
        S.RESERVE["agent"] = 9.0
        try:
            ans, job, calls = self.run_job([jrow("100", 1, None), jrow("100", 2, None)])
        finally:
            S.RESERVE.update(old)
        self.assertNotIn(("agent", None), calls)
        self.assertEqual(job["skipped"], ["agent"])
        self.assertIn("the agent stage was skipped by the cost cap", ans["evidence"]["reason"])

    def test_letters_become_pr_numbers_and_runs_are_marked(self):
        row = dict(jrow("100", 1, "90"), pool=["90", "91", "92"])
        L = S.letters(row)
        self.assertEqual(sorted(L.values()), ["90", "91", "92"])
        a = next(k for k, v in L.items() if v == "91")
        self.assertEqual(S.with_prs(f"Candidate {a} added it.", row), "PR #91 added it.")
        row = dict(row, pool=["90", "91", "92", "93", "94"])
        L = S.letters(row)
        self.assertEqual(S.with_prs("logic from D. A test (B) and I agree", row), f"logic from PR #{L['D']}. A test (PR #{L['B']}) and I agree")
        ans, _, _ = self.run_job([jrow("100", 1, "90"), jrow("100", 2, "90")])
        self.assertTrue(all(r["accepted"] for r in ans["evidence"]["judge_runs"]))

    def test_own_result_files_only(self):
        self.run_job([jrow("100", 1, "90"), jrow("100", 2, "90")])
        import os
        self.assertEqual(sorted(os.listdir(self.tmp)), ["results-v3-n8nflow-t1-run1.jsonl", "results-v3-n8nflow-t1-run2.jsonl"])


def reading(w, at, now):
    return {"W": w, "status": "allowed", "mtime": at.timestamp(), "age_min": (now - at).total_seconds() / 60}


class QuotaGate(unittest.TestCase):
    utc = lambda h, m=0: dt.datetime(2026, 10, 15, h, m, tzinfo=dt.timezone.utc)  # reset 17:00 UTC = 19:00 Berlin

    def gate(self, w, at, now, op=None):
        return S.quota_gate(op, now, reading(w, at, now))

    def test_limits(self):
        u = QuotaGate.utc
        self.assertTrue(self.gate(0.92, u(15, 55), u(16))[0])
        self.assertFalse(self.gate(0.93, u(15, 55), u(16))[0])  # limit 0.93 before the reset (owner, 15 Oct 11:40)
        self.assertFalse(self.gate(0.78, u(17, 25), u(17, 30))[0])
        self.assertTrue(self.gate(0.10, u(17, 25), u(17, 30))[0])

    def test_stale_reading_needs_operator_w(self):
        u = QuotaGate.utc
        ok, info = self.gate(0.10, u(17, 5), u(17, 50))
        self.assertFalse(ok)
        self.assertIn("no quota reading younger than 30 min", info["reason"])
        self.assertTrue(self.gate(0.10, u(17, 5), u(17, 50), op=0.30)[0])
        self.assertFalse(self.gate(0.10, u(17, 5), u(17, 50), op=0.80)[0])

    def test_operator_w_cannot_lower_a_reading_after_the_reset(self):
        u = QuotaGate.utc
        ok, info = self.gate(0.94, u(4), u(16), op=0.30)      # 12 h old, but after the last reset: a lower limit
        self.assertFalse(ok)
        self.assertEqual((info["W"], info["source"]), (0.94, "reading"))

    def test_reading_before_the_last_reset_is_ignored(self):
        u = QuotaGate.utc
        ok, info = self.gate(0.95, u(16, 30), u(17, 30), op=0.20)
        self.assertTrue(ok)
        self.assertEqual(info["source"], "operator")

    def test_higher_w_counts(self):
        u = QuotaGate.utc
        ok, info = self.gate(0.94, u(15, 59), u(16), op=0.10)
        self.assertFalse(ok)
        self.assertEqual(info["source"], "reading")


class Jobs(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp() + "/"

    def tearDown(self):
        shutil.rmtree(self.dir)

    def svc(self, stored=(None, None), sha="abc", gate=(True, {"W": 0.2}), runner=None):
        return S.Service(runner=runner or S.Runner(judge=None), gate=lambda w: gate, stored=lambda f: stored,
                         commit=lambda f: (sha, "p"), jobs_dir=self.dir)

    def test_replay_costs_nothing_and_is_saved(self):
        job = self.svc(stored=("holdout", {"origin_pr": "1"})).start("5", "auto")
        self.assertEqual((job["status"], job["cost_usd"]), ("done", 0.0))
        self.assertIn("set holdout", job["source"])
        self.assertEqual(job["kind"], "replay")
        self.assertIn("known_in", job)
        self.assertEqual(json.load(open(self.dir + job["id"] + ".json"))["answer"], {"origin_pr": "1"})

    def test_refusals(self):
        self.assertIn("no stored", self.svc().start("5", "replay")["error"])
        self.assertIn("local n8n history", self.svc(sha=None).start("5", "run")["error"])
        self.assertIn("quota gate", self.svc(gate=(False, {"reason": "W 0.90 >= limit 0.88"})).start("5", "run")["error"])

    def test_one_at_a_time(self):
        class Slow:
            def run(self, job, save):
                time.sleep(0.3)
                return {"origin_pr": None}
        s = self.svc(runner=Slow())
        first = s.start("5", "run")
        second = s.start("6", "run")
        self.assertEqual((first["status"], second["status"]), ("running", "refused"))
        self.assertIn("one fix at a time", second["error"])
        time.sleep(0.5)
        self.assertEqual(s.get(first["id"])["status"], "done")
        self.assertIsNone(s.busy)


class ResultsDir(unittest.TestCase):
    def test_stored_files_are_symlinks(self):
        tmp, old = tempfile.mkdtemp() + "/", C.HERE
        try:
            S.use_results_dir(tmp)
            self.assertEqual(C.HERE, tmp)
            link = tmp + "results-v3-holdout-run1.jsonl"
            self.assertTrue(os.path.islink(link))
            self.assertEqual(os.readlink(link), S.ATTR + "results-v3-holdout-run1.jsonl")
        finally:
            C.HERE = old
            shutil.rmtree(tmp)


class StoredDemoAnswers(unittest.TestCase):
    """Real stored v3 results, read by code ($0, git only). Only ids and answers are checked."""
    def test_demo_fixes(self):
        name, ans = S.stored_answer("25146")
        self.assertEqual((name, ans["origin_pr"], ans["stage"]), ("holdout", "24876", "judge"))
        self.assertTrue(ans["evidence"]["quote"])
        self.assertNotRegex(ans["evidence"]["reason"], r"[Cc]andidate [A-J]\b")
        name, ans = S.stored_answer("24040")
        self.assertEqual((name, ans["origin_pr"]), ("holdout", None))
        self.assertFalse(any(r["accepted"] for r in ans["evidence"]["judge_runs"]))


if __name__ == "__main__":
    unittest.main()
