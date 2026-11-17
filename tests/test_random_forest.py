"""B2 boundary, missingness, train-only imputation and model integrity checks."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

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
from test_evidence import CONTRACT, payload, record


class RandomForestTests(unittest.TestCase):
    def case(self, telemetry=None):
        return parse_case(record(payload() if telemetry is None else telemetry), "relay_train", 1, CONTRACT)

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
        np.testing.assert_equal(original, extract_features(parse_case(row, "relay_train", 1, CONTRACT)))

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
            if "[]" in spec["source_path"] and spec["statistic"] != "derived":
                self.assertTrue(np.isnan(value))
        derived = dict(zip((s["name"] for s in FEATURES), vector))
        self.assertEqual(derived["derived::fresh_neighbor_reports"], 0)
        self.assertTrue(np.isnan(derived["derived::neighbor_shortfall_mean"]))

    def test_derived_shortfalls_use_fresh_unique_monitors_and_keep_missingness(self):
        telemetry = payload()
        reports = telemetry["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        for item in reports: item["report_age_s"] = 1
        names = [s["name"] for s in FEATURES]
        vector = dict(zip(names, extract_features(self.case(telemetry))))
        self.assertEqual(vector["derived::fresh_neighbor_reports"], len(reports))
        self.assertLessEqual(vector["derived::neighbor_shortfall_min"], vector["derived::neighbor_shortfall_max"])
        reports[0]["report_age_s"] = 10 ** 6  # stale reports are excluded
        stale = dict(zip(names, extract_features(self.case(telemetry))))
        self.assertEqual(stale["derived::fresh_neighbor_reports"], len(reports) - 1)
        telemetry["raw_sources"]["other_watchdog_query"]["upstream_sent_counter"] = 0  # undefined ratio stays missing
        self.assertTrue(np.isnan(dict(zip(names, extract_features(self.case(telemetry))))["derived::counter_shortfall"]))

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
        failed = predict_forest(EvidenceCase("bad", "relay_train", 1, "invalid_input"), model)
        self.assertEqual(failed["execution_status"], "invalid_input")
        self.assertIsNone(failed["diagnosis"])

    def test_contract_mismatch_rejected_before_deserialization(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "rf_config.json").write_text(json.dumps({"method": "random_forest", "features": []}))
            with self.assertRaisesRegex(ValueError, "feature contract"):
                load_model(path)


if __name__ == "__main__":
    unittest.main()
