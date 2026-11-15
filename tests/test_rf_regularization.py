"""Regularization search bounds, reference controls and selection contract."""

import json
import unittest

from iov_diagnosis.data import ROOT
from iov_diagnosis.rf_regularization import candidates_for, select_best


class RegularizationTests(unittest.TestCase):
    def test_search_reproducible_and_controls_change_one_parameter(self):
        config = json.loads((ROOT / "configs/rf_regularization.json").read_text())
        candidates = candidates_for(config)
        self.assertEqual(candidates, candidates_for(config))
        self.assertEqual(len(candidates), 66)
        self.assertEqual(candidates[0]["parameters"]["n_estimators"], 200)
        for row in candidates[1:18]:
            self.assertEqual(sum(v != candidates[0]["parameters"][k] for k, v in row["parameters"].items()), 1)

    def test_fairness_cap_and_gap_tie_break(self):
        def row(i, f1, far, gap, trees=50):
            return {"index": i, "status": "completed", "validation": {"macro_f1": f1, "false_accusation_rate": far},
                    "accuracy_gap": gap, "parameters": {"n_estimators": trees}}
        rows = [row(0, .99, .06, .01), row(1, .90, .02, .05), row(2, .90, .02, .03), row(3, .90, .02, .03, 25)]
        self.assertEqual(select_best(rows, .05)["index"], 3)
        with self.assertRaises(ValueError):
            select_best(rows, .001)

    def test_invalid_budget_rejected_before_training(self):
        config = json.loads((ROOT / "configs/rf_regularization.json").read_text())
        for budget in (-1, 129, True):
            with self.assertRaises(ValueError):
                candidates_for({**config, "random_candidates": budget})


if __name__ == "__main__":
    unittest.main()
