"""Hand-counted scoring examples and exact threshold boundary regressions."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from fractions import Fraction
import json
import unittest

from iov_diagnosis.baseline import select_candidate
from iov_diagnosis.data import ROOT, EvidenceCase, parse_case
from iov_diagnosis.scoring import score_predictions
from iov_diagnosis.threshold import classify_counts, predict_threshold, validate_threshold


def fixture():
    actual = ["benign"] * 4 + ["malicious"] * 2 + ["insufficient_evidence"] * 2
    predicted = ["benign", "malicious", "insufficient_evidence", "malicious",
                 "malicious", "insufficient_evidence", "insufficient_evidence", "benign"]
    truth = [{"case_id": str(index), "split": "synthetic", "diagnosis": label}
             for index, label in enumerate(actual)]
    predictions = [{"case_id": str(index), "split": "synthetic", "diagnosis": label,
                    "execution_status": "failed" if index == 3 else "completed",
                    "runtime_s": 0.1, "agent_calls": 0, "tool_calls": 1}
                   for index, label in enumerate(predicted)]
    return truth, predictions


def count_case(received, forwarded):
    payload = {"window": {"start_s": 0, "end_s": 10, "duration_s": 10}, "raw_sources": {
        "watchdog_direct_observation": {"packets_overheard_received": received,
                                        "packets_overheard_forwarded": forwarded}
    }}
    contract = json.loads((ROOT / "configs/evidence_contract.json").read_text(encoding="utf-8"))
    return parse_case({"sample_id": "synthetic", "messages": [
        {"role": "user", "content": json.dumps(payload)}
    ]}, "relay_train", 1, contract)


class ScoringTests(unittest.TestCase):
    def test_eight_hand_counted_cases(self):
        truth, predictions = fixture()
        metrics, records = score_predictions(truth, predictions)
        self.assertEqual(metrics["confusion_matrix"]["counts"], [[1, 1, 1, 1], [0, 1, 1, 0], [1, 0, 1, 0]])
        self.assertEqual(metrics["false_accusation_rate"], {"numerator": 1, "denominator": 4, "value": 0.25})
        self.assertEqual(metrics["missed_detection_rate"]["value"], 0.5)
        self.assertEqual(metrics["accuracy"]["value"], 3 / 8)
        self.assertEqual(metrics["coverage"]["value"], 4 / 8)
        self.assertEqual(metrics["insufficient_evidence_rate"]["value"], 3 / 8)
        self.assertEqual(metrics["failure_rate"]["value"], 1 / 8)
        self.assertEqual(metrics["quality_on_decided_cases"]["value"], 2 / 4)
        self.assertAlmostEqual(metrics["per_class"]["benign"]["f1"], 1 / 3)
        self.assertEqual(metrics["per_class"]["malicious"]["f1"], 0.5)
        self.assertEqual(metrics["per_class"]["insufficient_evidence"]["f1"], 0.4)
        self.assertAlmostEqual(metrics["macro_f1"], float(Fraction(37, 90)))
        self.assertEqual(len(records), 8)
        self.assertEqual(records[3]["prediction"], "failure")
        self.assertEqual(metrics["cost"]["runtime_s"]["measured_cases"], 8)

    def test_abstaining_everywhere_has_zero_coverage_and_misses_attacks(self):
        truth, predictions = fixture()
        for prediction in predictions:
            prediction.update(diagnosis="insufficient_evidence", execution_status="completed")
        metrics, _ = score_predictions(truth, predictions)
        self.assertEqual(metrics["coverage"]["value"], 0)
        self.assertIsNone(metrics["quality_on_decided_cases"]["value"])
        self.assertEqual(metrics["missed_detection_rate"]["value"], 1)
        self.assertEqual(metrics["accuracy"]["value"], 2 / 8)

    def test_missing_predictions_stay_in_the_denominator(self):
        truth, _ = fixture()
        metrics, records = score_predictions(truth, [])
        self.assertEqual(metrics["failure_rate"]["value"], 1)
        self.assertEqual(metrics["failure_reasons"], {"missing_prediction": 8})
        self.assertEqual(metrics["accuracy"]["denominator"], 8)
        self.assertEqual(len(records), 8)
        self.assertIsNone(metrics["cost"]["runtime_s"]["mean_observed"])

    def test_duplicates_extra_ids_and_split_mismatch_fail(self):
        truth, predictions = fixture()
        for invalid in (predictions + [predictions[0]], [{**predictions[0], "case_id": "extra"}],
                        [{**predictions[0], "split": "wrong"}]):
            with self.assertRaises(ValueError):
                score_predictions(truth, invalid)

    def test_invalid_completed_output_is_a_failure(self):
        truth, predictions = fixture()
        predictions[0]["diagnosis"] = "unrecognized"
        predictions[1]["execution_status"] = []
        metrics, _ = score_predictions(truth, predictions)
        self.assertEqual(metrics["failure_reasons"]["invalid_output"], 2)

    def test_undefined_rates_and_absent_class_metrics(self):
        truth = [{"case_id": "x", "diagnosis": "insufficient_evidence"}]
        metrics, _ = score_predictions(truth, [])
        self.assertIsNone(metrics["false_accusation_rate"]["value"])
        self.assertIsNone(metrics["missed_detection_rate"]["value"])
        self.assertEqual(metrics["per_class"]["benign"]["precision"], 0)
        self.assertEqual(metrics["macro_f1"], 0)

    def test_order_does_not_affect_quality(self):
        truth, predictions = fixture()
        first, _ = score_predictions(truth, predictions)
        second, _ = score_predictions(list(reversed(truth)), list(reversed(predictions)))
        self.assertEqual(first["confusion_matrix"], second["confusion_matrix"])
        self.assertEqual(first["macro_f1"], second["macro_f1"])


class ThresholdTests(unittest.TestCase):
    def test_strict_cutoff_equality_uses_exact_arithmetic(self):
        self.assertEqual(classify_counts(10, 7, 0.3), "benign")
        self.assertEqual(classify_counts(10, 6, 0.3), "malicious")
        self.assertEqual(classify_counts(10, 10, 0), "benign")
        self.assertEqual(classify_counts(10, 0, 1), "benign")

    def test_bad_thresholds_fail(self):
        for value in (True, float("nan"), float("inf"), -0.1, 1.1, 10 ** 1000):
            with self.assertRaises(ValueError):
                validate_threshold(value)

    def test_undefined_counts_abstain_and_malformed_input_fails(self):
        for received, forwarded in ((0, 0), (None, 3), (2, 3)):
            prediction = predict_threshold(count_case(received, forwarded), 0.3)
            self.assertEqual(prediction["diagnosis"], "insufficient_evidence")
            self.assertEqual(prediction["execution_status"], "completed")
        prediction = predict_threshold(EvidenceCase("x", "relay_train", 1, "invalid_input", error="bad window"), 0.3)
        self.assertIsNone(prediction["diagnosis"])
        self.assertEqual(prediction["execution_status"], "invalid_input")

    def test_candidate_selection_respects_cap_and_tie_break(self):
        candidates = [{"threshold": threshold, "macro_f1": f1,
                       "false_accusation_rate": {"value": far}}
                      for threshold, f1, far in ((0.1, 0.9, 0.1), (0.2, 0.8, 0.04),
                                                 (0.3, 0.8, 0.03), (0.4, 0.8, 0.03))]
        self.assertEqual(select_candidate(candidates, 0.05)["threshold"], 0.4)
        with self.assertRaises(ValueError):
            select_candidate(candidates, 0)


if __name__ == "__main__":
    unittest.main()
