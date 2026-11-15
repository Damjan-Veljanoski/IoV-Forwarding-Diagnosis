"""B2 boundary, missingness, train-only imputation and model integrity checks."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

from iov_diagnosis.data import EvidenceCase, parse_case
from iov_diagnosis.random_forest import FEATURES, extract_features, load_model, predict_forest
from iov_diagnosis.rf_baseline import select_candidate
from test_evidence import CONTRACT, payload, record


class RandomForestTests(unittest.TestCase):
    def case(self, telemetry=None):
        return parse_case(record(payload() if telemetry is None else telemetry), "medium_train", 1, CONTRACT)

    def test_hidden_fields_identifiers_and_report_order_do_not_change_features(self):
        row = record(payload())
        original = extract_features(self.case())
        row["sample_id"] = "OTHER"
        row["ground_truth"] = {"true_behavior": "malicious_blackhole"}
        row["messages"][-1]["content"] = "UNRELATED ANSWER"
        telemetry = payload()
        telemetry["monitored_node"] = "OTHER"
        reports = telemetry["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        reports.reverse()
        for i, report in enumerate(reports):
            report["watchdog_id"] = f"different_{i}"
        row["messages"][0]["content"] = json.dumps(telemetry)
        np.testing.assert_equal(original, extract_features(parse_case(row, "medium_train", 1, CONTRACT)))

    def test_zero_missing_and_circular_heading(self):
        telemetry = payload()
        telemetry["raw_sources"]["watchdog_direct_observation"]["avg_forwarding_delay_ms"] = None
        telemetry["raw_sources"]["watchdog_direct_observation"]["observed_route_change_count"] = 0
        vector = dict(zip((s["name"] for s in FEATURES), extract_features(self.case(telemetry))))
        self.assertTrue(np.isnan(vector["raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms::value"]))
        self.assertEqual(vector["raw_sources.watchdog_direct_observation.observed_route_change_count::value"], 0)
        self.assertEqual(vector["raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg::observed_total_heading_change_deg"], 2)

    def test_duplicate_monitors_do_not_supply_aggregate(self):
        telemetry = payload()
        reports = telemetry["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        reports[1]["watchdog_id"] = reports[0]["watchdog_id"]
        vector = extract_features(self.case(telemetry))
        for spec, value in zip(FEATURES, vector):
            if "[]" in spec["source_path"]:
                self.assertTrue(np.isnan(value))

    def test_training_imputation_not_refit_and_invalid_case_failure(self):
        x = np.vstack([extract_features(self.case())] * 4)
        x[0, 0], x[1, 0], x[2, 0], x[3, 0] = 1, 3, 5, np.nan
        model = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
                          ("forest", RandomForestClassifier(n_estimators=5, random_state=42))])
        model.fit(x, ["benign", "malicious", "insufficient_evidence", "benign"])
        before = deepcopy(model["imputer"].statistics_)
        self.assertEqual(before[0], 3)
        self.assertEqual(predict_forest(self.case(), model)["execution_status"], "completed")
        np.testing.assert_equal(before, model["imputer"].statistics_)
        failed = predict_forest(EvidenceCase("bad", "medium_train", 1, "invalid_input"), model)
        self.assertEqual(failed["execution_status"], "invalid_input")
        self.assertIsNone(failed["diagnosis"])

    def test_selection_cap_ties_and_no_feasible_candidate(self):
        candidates = [{"index": i, "macro_f1": f, "false_accusation_rate": {"value": far}}
                      for i, f, far in ((0, .9, .1), (1, .8, .02), (2, .8, .01), (3, .8, .01))]
        self.assertEqual(select_candidate(candidates, .05)["index"], 2)
        with self.assertRaises(ValueError):
            select_candidate(candidates, 0)

    def test_contract_mismatch_rejected_before_deserialization(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "rf_config.json").write_text(json.dumps({"method": "random_forest", "features": []}))
            with self.assertRaisesRegex(ValueError, "feature contract"):
                load_model(path)


if __name__ == "__main__":
    unittest.main()
