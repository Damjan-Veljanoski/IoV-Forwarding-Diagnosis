"""Regularization search bounds, reference controls and selection contract."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

import json
import unittest

from iov_diagnosis.data import ROOT
from iov_diagnosis.rf_regularization import candidates_for, select_best


class RegularizationTests(unittest.TestCase):
    def test_search_reproducible_and_controls_change_one_parameter(self):
        # Synthetic search space: two one-parameter controls and three sampled candidates.
        config = {**json.loads((ROOT / "configs/rf_regularization.json").read_text()),
                  "controls": {"n_estimators": [7], "max_depth": [3]}, "random_candidates": 3,
                  "random_space": {"n_estimators": [5, 9], "max_depth": [2, 4, None]}}
        candidates = candidates_for(config)
        self.assertEqual(candidates, candidates_for(config))
        self.assertEqual(len(candidates), 6)
        reference = json.loads((ROOT / "configs/rf_regularization.json").read_text())["base_parameters"]
        self.assertEqual(candidates[0]["parameters"], reference)
        for row in candidates[1:3]:
            self.assertEqual(sum(v != candidates[0]["parameters"][k] for k, v in row["parameters"].items()), 1)
        # The shipped search is the reference forest plus five declared one-parameter controls (T25 declaration).
        shipped = candidates_for(json.loads((ROOT / "configs/rf_regularization.json").read_text()))
        self.assertEqual([c["origin"] for c in shipped], ["reference", "control:max_depth=8", "control:max_depth=16",
                                                         "control:min_samples_leaf=5", "control:min_samples_leaf=20",
                                                         "control:class_weight=balanced"])
        for row in shipped[1:]:
            self.assertEqual(sum(v != shipped[0]["parameters"][k] for k, v in row["parameters"].items()), 1)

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
