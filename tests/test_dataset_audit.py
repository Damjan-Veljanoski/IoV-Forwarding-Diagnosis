"""Regression checks with synthetic records, independent of the course archive."""

from collections import defaultdict, Counter
import importlib.util
import io
import json
from pathlib import Path
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("audit", ROOT / "scripts/audit_dataset.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class DatasetAuditTests(unittest.TestCase):
    def test_missing_null_and_zero_remain_distinct(self):
        self.assertEqual(audit.values_at({}, "evidence.delay"), [])
        self.assertEqual(audit.values_at({"evidence": {"delay": None}}, "evidence.delay"), [None])
        self.assertEqual(audit.values_at({"evidence": {"delay": 0}}, "evidence.delay"), [0])
        inventory = audit.inventory({"missing_monitors": [], "delay": None, "received": 0})
        self.assertEqual(inventory["missing_monitors"]["empty_list"], 1)
        self.assertEqual(inventory["delay"]["NoneType"], 1)
        self.assertEqual(inventory["received"]["int"], 1)

    def test_bad_timestamps_and_nonfinite_numbers_fail(self):
        with self.assertRaises(ValueError):
            audit.validate_numeric(float("nan"), {"path": "delay", "kind": "number"})
        with self.assertRaises(ValueError):
            audit.validate_numeric(True, {"path": "count", "kind": "integer"})
        with self.assertRaises(ValueError):
            audit.validate_numeric(10 ** 1000, {"path": "count", "kind": "integer"})
        with self.assertRaises(ValueError):
            audit.validate_evidence(
                {"window": {"start_s": 0, "end_s": 10, "duration_s": 12}},
                {"fields": []}, defaultdict(Counter),
            )

    def test_malformed_and_unknown_labels_are_accounted_for(self):
        row = {
            "sample_id": "SYNTHETIC_ONLY",
            "ground_truth": {"true_behavior": "unrecognized"},
            "messages": [{"role": "user", "content": json.dumps({
                "session_id": "test_session", "monitored_node": "test_relay"
            })}],
        }
        content = json.dumps(row).encode() + b"\n{broken JSON\n"
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("Monitoring-Dataset/synthetic_sft.jsonl", content)
        with zipfile.ZipFile(stream) as archive:
            result, _ = audit.audit_split(archive, "synthetic", 2, {"fields": []}, {})
        self.assertEqual(result["counts"]["rows"], 2)
        self.assertEqual(result["counts"]["invalid_rows"], 2)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(result["error_examples"]), 2)


if __name__ == "__main__":
    unittest.main()
