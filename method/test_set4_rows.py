"""The published set 4 rows give the numbers in the README results table."""
import unittest

import recompute_set4 as R


class Set4Rows(unittest.TestCase):
    def setUp(self):
        self.rows = R.load()
        self.r = R.compute(self.rows)

    def test_rows(self):
        self.assertEqual(len(self.rows), 34)
        self.assertEqual(len({x["pr"] for x in self.rows}), 34)
        for x in self.rows:
            self.assertEqual(x["v4_hit"] == "1", x["v4_grade"] == "2")
            self.assertEqual(x["plain_hit_first7"] == "1", x["plain_grade_first7"] == "2")

    def test_results_table(self):
        r = self.r
        self.assertEqual(r["K"], 7)
        self.assertEqual((r["v4_hits"], r["plain_hits_first_K"], r["plain_hits_all"]), (14, 11, 11))
        self.assertEqual(r["paired_both_onlyv4_onlyplain_neither"], (10, 4, 1, 19))
        self.assertAlmostEqual(r["mcnemar_exact_p"], 0.375, places=6)
        for got, want in zip(r["v4_cp95"] + r["plain_cp95"], (0.2465, 0.593, 0.1739, 0.5053)):
            self.assertAlmostEqual(got, want, places=4)

    def test_alerts_and_cost(self):
        r = self.r
        self.assertEqual((round(r["v4_alerts_per_pr"], 1), round(r["plain_alerts_per_pr"], 1)), (6.4, 1.7))
        self.assertEqual((round(r["v4_usd_per_pr"], 2), round(r["plain_usd_per_pr"], 2)), (7.60, 1.21))
        self.assertEqual(r["plain_void_audit_fault"], ["41648", "42076"])

    def test_mcnemar_without_audit_fault(self):
        # README: without the fault the result could be 14 against 12, p = 0.63
        self.assertAlmostEqual(R.mcnemar_exact(3, 1), 0.625, places=6)


if __name__ == "__main__":
    unittest.main()
