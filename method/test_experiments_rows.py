"""The published experiment rows give the numbers in docs/EXPERIMENTS.md."""
import math
import unittest

import recompute_experiments as R


class ExperimentRows(unittest.TestCase):
    def setUp(self):
        self.rows = R.load()

    def test_rows(self):
        self.assertEqual(len(self.rows), 34)
        self.assertEqual(len({r["pr"] for r in self.rows}), 34)
        self.assertEqual(sum(1 for r in self.rows if r["p1_control_k7"] != ""), 10)

    def test_rejudge(self):
        h = lambda c: R.hits(self.rows, c)
        self.assertEqual((h("v4_k1"), h("v4_k3"), h("v4_k7")), (5, 10, 13))
        self.assertEqual((h("plain_k1"), h("plain_k3"), h("plain_k7")), (7, 10, 11))
        for k, p in ((1, 0.625), (3, 1.0), (7, 0.625)):
            self.assertAlmostEqual(R.paired(self.rows, f"v4_k{k}", f"plain_k{k}")[1], p, places=6)

    def test_pilot_orders_ticket_vote(self):
        h = lambda c: R.hits(self.rows, c)
        self.assertEqual([h(f"{r}_k7") for r in ("b1", "b2", "p51", "p52", "td1", "td2")], [9, 9, 9, 7, 10, 10])
        self.assertEqual([h(c) for c in ("order_voter_k3", "order_ranker1_k3", "order_ranker2_k3")], [12, 10, 9])
        self.assertEqual(h("ticket_leak"), 3)
        self.assertEqual((h("p1_control_k7"), h("p1_ticket_k7"), h("p1_control_k3"), h("p1_ticket_k3")), (6, 5, 4, 3))
        self.assertEqual([h(f"e3_k{k}") for k in (1, 3, 7)], [7, 11, 11])
        self.assertEqual([h(f"e7_k{k}") for k in (1, 3, 7)], [8, 12, 13])

    def test_designs_table(self):
        """Each row of designs.csv equals its source columns (mean over the runs, rounded)."""
        import csv
        with open(R.ROWS.parent / "designs.csv", newline="") as f:
            for d in csv.DictReader(f):
                cols = d["source_columns"].split()
                k3c = [c for c in cols if c.endswith("_k3")]
                k7c = [c for c in cols if c.endswith("_k7")]
                half_up = lambda x: math.floor(x + 0.5)   # a mean of 2 runs such as 9.5 shows as 10
                k3 = half_up(sum(R.hits(self.rows, c) for c in k3c) / len(k3c))
                k7 = half_up(sum(R.hits(self.rows, c) for c in k7c) / len(k7c))
                self.assertEqual((int(d["k3"]), int(d["k7"])), (k3, k7), d["design"])

    def test_never_found(self):
        self.assertEqual(len(R.never_found(self.rows)), 15)
        self.assertEqual(len(R.never_found_in_columns(self.rows)), 16)

    def test_vote_outputs(self):
        h = lambda c: R.hits(self.rows, c)
        self.assertEqual([h(f"{t}_k3_known") for t in ("e2a", "e2b", "e2c")], [12, 12, 9])
        self.assertEqual(sum(int(r["e3_clusters"]) for r in self.rows), 96)
        self.assertEqual(sum(int(r["e7_clusters"]) for r in self.rows), 150)
        self.assertEqual(R.paired(self.rows, "e3_k3", "plain_k3")[0][1:3], (1, 0))

    def test_power(self):
        self.assertAlmostEqual(R.power(34, 6 / 34, 0.10), 0.13, places=2)
        self.assertAlmostEqual(R.power(34, 6 / 34, 0.15), 0.37, places=2)
        self.assertIsNone(R.power(34, 6 / 34, 0.20))
        self.assertAlmostEqual(R.power(34, 12 / 34, 0.30), 0.86, places=2)


if __name__ == "__main__":
    unittest.main()
