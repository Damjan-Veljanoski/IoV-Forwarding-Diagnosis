"""Declared validation selection by deterministic replay (synthetic archive, mock transport)."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from iov_diagnosis import select_policy
from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import read, registry, run_batch
from test_evidence import payload, record
from test_workflow import script_for


class SelectPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.archive, spec = self.root / "data.zip", self.root / "mock.json"
        cases = ["CASE_A", "CASE_B"]
        with zipfile.ZipFile(self.archive, "w") as z:
            rows = []
            for name, behavior in zip(cases, ("honest_congestion_full_queue", "malicious_blackhole")):
                row = record(payload()); row["sample_id"] = name
                row["ground_truth"] = {"true_behavior": behavior}
                rows.append(json.dumps(row))
            z.writestr("Monitoring-Dataset/relay_train_sft.jsonl", "\n".join(rows) + "\n")
        write_json(spec, {"version": 1, "origin": "synthetic", "cases": {name: {"collaborative": script_for(), "single": {
            "diagnosis": "benign", "confidence": .9, "evidence_cited": [], "rationale": "Synthetic"}} for name in cases}})
        self.policy = Path(os.environ["IOV_DECISION_POLICY"])
        self.run = self.root / "run"
        with patch("iov_diagnosis.batch.registry", return_value=dict(registry(), concurrency=1)):
            run_batch(self.archive, "relay_train", cases, ["collaborative"], 1, self.run, mock_path=spec, policy_path=self.policy)
        self.plan = self.root / "plan.json"
        plan = read(Path(select_policy.ROOT) / "configs/experiment_plan_relay.json")
        plan["validation"]["policy_selection"]["grid"] = {"theta_high": [0.3, 0.6], "theta_benign": [0.4, 0.6], "kappa_min": [0.6],
                                                          "K_min": [0.4], "monitor_min_rssi_dbm": [-70]}
        write_json(self.plan, plan)

    def tearDown(self):
        self.temporary.cleanup()

    def select(self, output, base=None):
        argv = ["select_policy", "--run-dir", str(self.run), "--archive", str(self.archive), "--split", "relay_train",
                "--plan", str(self.plan), "--base-policy", str(base or self.policy), "--output-dir", str(output)]
        with patch.object(sys, "argv", argv):
            select_policy.main()
        return read(output / "selection.json")

    def test_replay_reproduces_run_and_selects_declared_grid(self):
        selection = self.select(self.root / "selection")
        self.assertEqual(selection["replay_consistency"], {"cases": 2, "mismatches": 0})
        self.assertEqual(selection["candidates"], 4)
        self.assertTrue(set(selection["changed_keys"]) <= set(selection["declaration"]["tuned_keys"]))
        selected = read(self.root / "selection/selected_policy.json")
        self.assertEqual({k: selected[k] for k in selection["selected"]["settings"]}, selection["selected"]["settings"])
        self.assertEqual((self.root / "selection/base_policy.json").read_bytes(), self.policy.read_bytes())

    def test_wrong_base_policy_and_tampered_trace_are_refused(self):
        other = self.root / "other.json"
        write_json(other, {**read(self.policy), "theta_high": 0.1})
        with self.assertRaises(SystemExit):
            self.select(self.root / "bad-base", base=other)
        trace = next((self.run / "cases").rglob("trace.json"))
        trace.write_text(trace.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.select(self.root / "bad-trace")


if __name__ == "__main__":
    unittest.main()
