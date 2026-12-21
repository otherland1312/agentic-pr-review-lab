"""Unit tests for the Code node of the "Bug attribution" workflow (mocked attr-service answers, no network),
and a shape check of bug-attribution.json (run build_bug_attribution.py first).

    python3 -m unittest -v test_bug_attribution        # from n8n/code/
"""
import json
import unittest

from test_code_nodes import HERE, run_node

FIX = {"number": 900001, "title": "fix(editor): synthetic fix (test data)", "url": "https://github.com/n8n-io/n8n/pull/900001",
       "mergedAt": "2026-02-01T10:00:00Z", "files": [{"filename": "a.ts"}, {"filename": "b.ts"}]}
NEW_FIX = dict(FIX, number=900003, mergedAt="2026-09-18T10:00:00Z")
TRAIL = {"execution": "77", "startedAt": "2026-10-15T10:00:00.000+02:00"}
FOUND = {"id": "j1", "status": "done", "cost_usd": 0.0, "cap_usd": 3.0, "kind": "replay", "stored_set": "holdout",
         "stored_date": "2026-10-07", "known_in": ["holdout"],
         "answer": {"origin_pr": "900002", "stage": "judge", "stage_detail": "judge", "confidence": "high (2 of 2 judge runs name this PR)",
                    "evidence": {"role": "writer", "quote": "+  const x = a | b;", "reason": "pinned data is dropped",
                                 "judge_runs": [{"run": 1, "origin": "900002", "confidence": "high", "accepted": True},
                                                {"run": 2, "origin": "900002", "confidence": "medium", "accepted": True}]}}}
ORIGIN = {"number": 900002, "title": "feat(editor): synthetic origin (test data)", "url": "https://github.com/n8n-io/n8n/pull/900002",
          "mergedAt": "2026-01-10T09:00:00Z"}


def note(job, origin=None, fix=FIX):
    [out] = run_node("attribution_note.py", {"fix": fix, "attribution": job, "origin": origin, "trail": TRAIL})
    return out


class AttributionNote(unittest.TestCase):
    def test_replay_with_origin(self):
        out = note(FOUND, ORIGIN)
        md = out["note_md"]
        self.assertTrue(md.startswith("**REPLAY – stored answer, no model call in this execution.** The answer comes from an "
                                      "earlier run of the frozen attribution system (version 3) on set holdout, finished 2026-10-07."))
        self.assertIn("**Draft only.**", md)
        self.assertIn("> Answer below = model claim.\n> Measured before (33 held-back past fixes): 23 of 24 answers right", md)
        self.assertIn("**Known case:** this fix is one of the 33 holdout fixes, so this run repeats a scored case; the fix was "
                      "merged before the model's training cutoff (2026-06), so the model may know it. This run is a repeat, "
                      "not a new prediction.", md)
        self.assertIn("**Origin PR: #900002** feat(editor): synthetic origin (test data)", md)
        self.assertIn("**Stage that decided:** judge", md)
        self.assertIn("**Role:** this PR wrote the faulty code (model claim)", md)
        self.assertIn("+  const x = a | b;", md)
        self.assertIn("Reason given by the judge (model claim): pinned data is dropped", md)
        self.assertIn("| 2 | #900002 | medium | yes |", md)
        self.assertIn("Cost: $0.00 (no model call in this execution).", md)
        self.assertNotIn("n/a", md)
        self.assertNotIn("Same stages and rules", md)
        self.assertEqual(out["file_name"], "fix-900001-replay-20261015100000-e77.md")
        self.assertEqual(out["summary"], {"mode": "replay", "originFound": True, "originPr": "900002", "stage": "judge",
                                          "status": "done", "costUsd": 0.0})

    def test_fresh_run_known_holdout_case_keeps_the_line(self):
        md = note(dict(FOUND, kind="fresh", stored_set=None, cost_usd=0.17), ORIGIN)["note_md"]
        self.assertTrue(md.startswith("**FRESH RUN** – the frozen attribution system (version 3) ran in this execution "
                                      "(model calls, $0.17)."))
        self.assertIn("one of the 33 holdout fixes", md)
        self.assertIn("Same stages and rules as the holdout run; the input text and tool versions can differ.", md)

    def test_fresh_run_after_cutoff_is_not_a_known_case(self):
        job = dict(FOUND, kind="fresh", stored_set=None, known_in=["checkattr"],
                   answer={"origin_pr": "33561", "stage": "agent", "confidence": "high",
                           "evidence": {"role": "trigger", "quote": "+ x",
                                        "judge_runs": [{"run": 1, "origin": None, "claimed": "27000", "rejected": ["quote_not_found"],
                                                        "confidence": "high", "accepted": False}]}})
        out = note(job, None, NEW_FIX)
        md = out["note_md"]
        self.assertNotIn("Known case", md)
        self.assertIn("**Role:** this PR is the trigger: after it, older code failed (model claim)", md)
        self.assertIn("none (claimed #27000; rejected by code check: quote not in its diff)", md)
        self.assertEqual(out["file_name"], "fix-900003-run-20261015100000-e77.md")
        self.assertEqual(out["summary"]["mode"], "run")

    def test_dev_set_is_in_sample(self):
        md = note(dict(FOUND, stored_set="dev", known_in=["dev"]), ORIGIN, NEW_FIX)["note_md"]
        self.assertIn("**Known case:** this fix is in the dev set that was used to build the system (in-sample", md)

    def test_honest_abstention(self):
        job = dict(FOUND, answer={"origin_pr": None, "stage": None, "confidence": None,
                                  "evidence": {"reason": "the judge runs do not agree on one PR; the agent found no supported cause",
                                               "judge_runs": [{"run": 1, "origin": None, "confidence": "low"}]}})
        out = note(job)
        md = out["note_md"]
        self.assertIn("**Abstained.**", md)
        self.assertIn("not a statement that no origin PR exists", md)
        self.assertIn("Why: the judge runs do not agree on one PR", md)
        self.assertIn("Judge runs (not accepted:", md)
        self.assertIn("| 1 | none | low | no |", md)
        self.assertNotIn("Origin PR: #", md)
        self.assertFalse(out["summary"]["originFound"])

    def test_refused_is_not_a_fresh_run_and_not_an_abstention(self):
        out = note({"id": "j2", "status": "refused", "kind": "fresh", "known_in": ["holdout"],
                    "error": "quota gate: W 0.95 >= limit 0.93 (reading)"})
        md = out["note_md"]
        self.assertTrue(md.startswith("**REFUSED – no model call.** The quota check stopped the run. No answer about this fix."))
        for text in ("FRESH RUN", "Abstained", "Answer below", "Known case", "Judge run"):
            self.assertNotIn(text, md)
        self.assertIn("- Detail: quota gate: W 0.95 >= limit 0.93 (reading)", md)
        self.assertEqual(out["summary"]["mode"], "refused")
        self.assertIn("-refused-", out["file_name"])

    def test_error_and_empty_input(self):
        md = note({"id": "j3", "status": "error", "kind": "fresh", "cost_usd": 0.31, "error": "judge: unparsed"})["note_md"]
        self.assertTrue(md.startswith("**ERROR – the run stopped with an error.** No answer about this fix."))
        self.assertIn("Cost so far: $0.31.", md)
        md = note({})["note_md"]
        self.assertTrue(md.startswith("**ERROR"))
        self.assertNotIn("n/a", md)

    def test_hunt_names_the_replaced_writer(self):
        job = dict(FOUND, answer={"origin_pr": "28104", "stage": "hunt", "confidence": "validated trigger",
                                  "evidence": {"role": "trigger", "quote": "+ enabled: true", "replaced_writer": "20001"}})
        md = note(job, None)["note_md"]
        self.assertIn("trigger hunt", md)
        self.assertIn("first named #20001", md)
        self.assertIn("(title not fetched)", md)


class WorkflowShape(unittest.TestCase):
    """bug-attribution.json: read-only on GitHub, no credentials, draft stays local, separate "not run" branch."""
    def setUp(self):
        self.wf = json.loads((HERE.parent / "bug-attribution.json").read_text())
        self.nodes = {n["name"]: n for n in self.wf["nodes"]}

    def test_read_only_and_local(self):
        nodes = self.nodes
        self.assertTrue(all(n["type"].startswith("n8n-nodes-base.") for n in nodes.values()))
        self.assertFalse(any("credentials" in n for n in nodes.values()))
        for n in nodes.values():
            if "github" in str(n["parameters"].get("url", "")):
                self.assertEqual(n["parameters"]["method"], "GET", n["name"])
        self.assertTrue(nodes["Save note (local only)"]["parameters"]["fileName"].startswith("=/home/node/.n8n-files/bug-attribution/"))
        targets = {c["node"] for out in self.wf["connections"].values() for slot in out["main"] for c in slot}
        stickies = {k for k, n in nodes.items() if n["type"].endswith("stickyNote")}
        self.assertEqual(set(nodes) - targets - stickies, {"Fix PR in (webhook)"})

    def test_branches(self):
        c = self.wf["connections"]
        self.assertEqual([[x["node"] for x in slot] for slot in c["Job ran?"]["main"]],
                         [["Origin PR named?"], ["Not run (refused or error)"]])
        self.assertEqual([[x["node"] for x in slot] for slot in c["Origin PR named?"]["main"]],
                         [["Fetch origin PR"], ["Abstained (no origin PR)"]])

    def test_node_references_exist(self):
        text = json.dumps(self.wf)
        import re
        for ref in set(re.findall(r"\$\('([^']+)'\)", text)):
            self.assertIn(ref, self.nodes, ref)

    def test_stickies_do_not_cover_node_text(self):
        """Each column sticky ends its text above the nodes: header + at most 5 short lines."""
        for n in self.nodes.values():
            if n["type"].endswith("stickyNote") and n["name"] != "Title":
                self.assertLessEqual(len(n["parameters"]["content"].split("\n")), 6, n["name"])


if __name__ == "__main__":
    unittest.main()
