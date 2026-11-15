"""Analytical probability checks and feature-removal boundary regressions."""

import json
import unittest
import warnings

import numpy as np
from sklearn.metrics import mutual_info_score

from iov_diagnosis.data import ROOT
from iov_diagnosis.feature_study import (entropy_bits, groups_for_features, make_model,
    metric_changes, metrics_for, mutual_information, permute_group, probabilities,
    labels_from_probabilities, validate_config)
from iov_diagnosis.random_forest import FEATURES
from iov_diagnosis.scoring import LABELS, score_predictions


class FeatureStudyTests(unittest.TestCase):
    def test_entropy_known_cases_and_confident_error(self):
        p = np.asarray([[1., 0, 0], [1/3, 1/3, 1/3], [0, .5, .5]])
        np.testing.assert_allclose(entropy_bits(p), [0, np.log2(3), 1])
        metrics = metrics_for(np.asarray(["malicious", "benign", "insufficient_evidence"]), p)
        self.assertGreater(metrics["log_loss_nats"], 1)
        self.assertEqual(labels_from_probabilities(p)[2], "insufficient_evidence")

    def test_metrics_match_common_scorer_and_entropy_direction(self):
        y = np.asarray(["benign", "malicious", "insufficient_evidence", "benign"])
        p = np.asarray([[0, 1., 0], [.1, .8, .1], [.1, .2, .7], [.9, .05, .05]])
        m = metrics_for(y, p)
        truth = [{"case_id": str(i), "diagnosis": label} for i, label in enumerate(y)]
        predicted = [{"case_id": str(i), "diagnosis": label, "execution_status": "completed"}
                     for i, label in enumerate(labels_from_probabilities(p))]
        common, _ = score_predictions(truth, predicted)
        self.assertEqual(m["macro_f1"], common["macro_f1"])
        self.assertEqual(m["false_accusation_rate"], .5)
        self.assertEqual(m["coverage"], .75)
        altered = dict(m, macro_f1=m["macro_f1"]-.1, mean_entropy_bits=m["mean_entropy_bits"]+.2)
        delta = metric_changes(m, altered)
        self.assertAlmostEqual(delta["macro_f1_loss"], .1)
        self.assertAlmostEqual(delta["entropy_increase_bits"], .2)
        # Explicitly verify probability/class alignment; sklearn sorts label strings.
        calibrated_fixture = np.asarray([[.8, .1, .1], [.1, .8, .1], [.1, .1, .8]])
        perfect = metrics_for(np.asarray(LABELS), calibrated_fixture)
        self.assertAlmostEqual(perfect["log_loss_nats"], -np.log(.8))
        self.assertAlmostEqual(perfect["multiclass_brier_sum"], .06)

    def test_group_permutation_preserves_internal_relations_and_missingness(self):
        x = np.asarray([[1, 10, 7], [2, 20, 8], [np.nan, np.nan, 9], [3, 30, 10]])
        p = permute_group(x, [0, 1], 42)
        np.testing.assert_equal(x[:, 2], p[:, 2])
        np.testing.assert_equal(np.isnan(p[:, 0]), np.isnan(p[:, 1]))
        np.testing.assert_allclose(p[:, 0]*10, p[:, 1])
        np.testing.assert_equal(p, permute_group(x, [0, 1], 42))

    def test_groups_cover_parent_summaries_and_bundle_overlap(self):
        groups = groups_for_features(FEATURES, {"radio": ["rssi"]})
        sources = [g for g in groups if g["kind"] == "source"]
        self.assertEqual(len(sources), 18)
        self.assertEqual(sorted(i for g in sources for i in g["columns"]), list(range(37)))
        self.assertEqual(len(groups[-1]["columns"]), 12)

    def test_removal_drops_indicators_and_imputation_uses_fit_rows(self):
        x = np.asarray([[1, np.nan, 4], [3, 2, np.nan], [5, 4, 8], [7, 6, 10],
                        [9, 8, 12], [11, 10, 14]])
        y = np.asarray([LABELS[i % 3] for i in range(6)])
        params = {"n_estimators": 5, "random_state": 42, "n_jobs": 1}
        full = make_model(params).fit(x, y)
        self.assertEqual(full["imputer"].indicator_.features_.tolist(), [1, 2])
        reduced = make_model(params).fit(x[:, [0, 2]], y)
        self.assertEqual(reduced["imputer"].indicator_.features_.tolist(), [1])
        before = reduced["imputer"].statistics_.copy()
        self.assertEqual(before[0], 6)
        p = probabilities(reduced, np.asarray([[1000, np.nan]]))
        self.assertAlmostEqual(float(p.sum()), 1)
        np.testing.assert_equal(before, reduced["imputer"].statistics_)

    def test_mi_discrete_known_signal_is_one_bit(self):
        features = [FEATURES[0]]
        x = np.tile([0., 1.], 100).reshape(-1, 1)
        y = np.tile(["benign", "malicious"], 100)
        rows = mutual_information(x, y, features, {"mi_seeds": [42, 43], "mi_neighbors": 3, "seed": 42}, 0)
        self.assertAlmostEqual(rows[0]["mi_bits_mean"], 1)
        self.assertAlmostEqual(rows[0]["target_entropy_bits"], 1)
        self.assertLess(rows[0]["shuffled_label_mi_bits"], .1)

    def test_fractional_imputed_count_is_a_discrete_category(self):
        # A median between two integer counts is fractional. The discrete MI
        # estimator still counts unique categories; sklearn warns about dtype.
        x = np.asarray([0., np.nan, 1., 2., 3., np.nan]).reshape(-1, 1)
        y = np.asarray(["benign", "malicious", "benign", "malicious", "benign", "malicious"])
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Clustering metrics expects discrete values")
            rows = mutual_information(x, y, [FEATURES[0]], {"mi_seeds": [42], "mi_neighbors": 3, "seed": 42}, 0)
        encoded = np.unique(np.nan_to_num(x[:, 0], nan=1.5), return_inverse=True)[1]
        expected = mutual_info_score(encoded, y) / np.log(2)
        self.assertAlmostEqual(rows[0]["mi_bits_mean"], expected)

    def test_nontraining_split_and_invalid_limits_are_rejected(self):
        c = json.loads((ROOT / "configs/feature_study.json").read_text())
        validate_config(c)
        for invalid in ({**c, "split": "medium_test"}, {**c, "folds": 1}, {**c, "permutation_repeats": 0}):
            with self.assertRaises(ValueError):
                validate_config(invalid)


if __name__ == "__main__":
    unittest.main()
