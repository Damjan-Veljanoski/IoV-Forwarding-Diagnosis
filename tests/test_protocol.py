"""ID-only preparation and freeze evidence gates, using synthetic archives only."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import read, run_batch
from iov_diagnosis.batch_score import score_batch
from iov_diagnosis.data import ROOT, SPLITS
from iov_diagnosis.diagnose import digest
from scripts import prepare_protocol as tool
from test_evidence import payload, record


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.archive, self.audit = self.root / "synthetic.zip", self.root / "audit.json"
        self.counts = {name: 2 for name in SPLITS}
        specs = {}
        with zipfile.ZipFile(self.archive, "w") as z:
            for split in self.counts:
                ids = [split + "_A", split + "_B"]
                rows = []
                for name in ids:
                    row = record(payload()); row["sample_id"] = name
                    row["ground_truth"] = {"true_behavior": "honest_normal"}
                    row["reference_secret"] = "NEVER_EXPORT_REFERENCE_OR_TRUTH"
                    rows.append(json.dumps(row))
                raw = ("\n".join(rows) + "\n").encode()
                member = f"Monitoring-Dataset/{split}_sft.jsonl"
                z.writestr(member, raw)
                specs[split] = {"member": member, "expected_rows": 2, "sha256": hashlib.sha256(raw).hexdigest(),
                                "ordered_sample_ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest()}
        write_json(self.audit, {"status": "passed", "split_version": "relay-split-v1", "source_partitions_preserved": True,
                                 "archive_sha256": digest(self.archive), "splits": specs})
        self.bundle = self.root / "prepared"
        self.inputs = deepcopy(tool.DEFAULTS)
        self.inputs["environment"] = Path(__file__).resolve().parent / "fixtures/environment_test.json"
        self.policy = self.root / "policy.json"
        write_json(self.policy, read(self.inputs["policy"]))
        self.inputs["policy"] = self.policy
        plan_fixture = read(tool.RELAY_PLAN)
        plan_fixture["status"] = "development_candidate_not_frozen"
        self.plan_path = self.root / "plan.json"
        write_json(self.plan_path, plan_fixture)
        with patch.object(tool, "SPLITS", self.counts):
            self.manifest = tool.prepare(self.bundle, self.archive, self.audit, plan_path=self.plan_path, inputs=self.inputs)
        self.receipt_path = self.root / "readiness.json"
        self.receipt = read(self.bundle / "readiness.template.json")
        write_json(self.receipt_path, self.receipt)

    def tearDown(self):
        self.temporary.cleanup()

    def fake_executor_init(self, executor, *args, **kwargs):
        executor.policy = read(self.policy)
        executor.workflow = read(tool.DEFAULTS["workflow"])

    def completed_evidence(self, include_failure=False, gpu_policy=None):
        """Fabricated transport outputs are isolated to this temporary unit fixture."""
        self.receipt["operator"] = "synthetic unit-test operator"
        for task in ("T10", "T12"):
            path = self.root / (task + ".json")
            write_json(path, {"purpose": "synthetic unit fixture, NOT live acceptance"})
            self.receipt[task].update(status="passed", artifact=str(path), sha256=digest(path), conclusion="Synthetic test-only conclusion")
        self.receipt["T12"].update(estimated_gpu_hours=2., available_gpu_hours=3.,
                                  pilot_cases_per_method={m: 10 for m in tool.METHODS[2:]})
        for entry in self.receipt["decisions"].values():
            entry.update(status="resolved", rationale="Synthetic fixture decision, not an actual configuration selection")
        refs = []
        def fake_predict(executor, case, method, sink):
            result = {"execution_status": "completed", "diagnosis": "benign", "runtime_s": .01,
                      "agent_calls": 0 if method in tool.CPU else 1, "tool_calls": 4,
                      "prompt_tokens": None, "completion_tokens": None}
            if include_failure and method == "single_agent" and case.case_id.endswith("_A"):
                result.update(execution_status="invalid_report", diagnosis=None)
            sink(result)
            return result
        for job in self.manifest["jobs"][:2]:
            run_dir = self.root / job["id"]
            with patch("iov_diagnosis.batch.Executor.__init__", new=lambda executor, *a, **kw: self.fake_executor_init(executor, *a, **kw)), patch("iov_diagnosis.batch.Executor.predict", new=fake_predict):
                run_batch(self.archive, job["split"], read(self.bundle / job["cases"]), job["methods"], job["repeats"], run_dir,
                          policy_path=gpu_policy if gpu_policy and job["group"] == "gpu" else self.policy,
                          threshold_path=self.inputs["threshold"], rf_dir=self.inputs["rf"],
                          environment_path=self.inputs["environment"] if job["group"] == "gpu" else None)
            score = score_batch(run_dir, self.archive)
            refs.append({"job_id": job["id"], "run_dir": str(run_dir), "score_directory": str(score.relative_to(run_dir))})
        self.receipt["validation_runs"] = refs
        write_json(self.receipt_path, self.receipt)

    def test_preparation_has_full_separate_id_lists_and_no_predictions_or_reference_content(self):
        self.assertEqual(self.manifest["status"], "prepared_not_frozen")
        self.assertEqual(len(self.manifest["jobs"]), 10)
        self.assertEqual(set(self.manifest["case_counts"]), set(SPLITS))
        for path in self.bundle.rglob("*.json"):
            text = path.read_text()
            self.assertNotIn("NEVER_EXPORT_REFERENCE_OR_TRUTH", text)
            self.assertNotIn('"ground_truth"', text)
        self.assertFalse(list(self.bundle.rglob("predictions.jsonl")))
        self.assertEqual(tool.verify_preparation(self.bundle), self.manifest)
        jobs = {j["id"]: j for j in self.manifest["jobs"]}
        self.assertEqual(jobs["relay_test_cpu"]["expected_predictions"], 4)
        self.assertEqual(jobs["relay_test_gpu"]["expected_predictions"], 18)  # 2 cases x 3 LLM methods x 3 repetitions
        self.assertEqual(jobs["easy_test_gpu"]["expected_predictions"], 6)  # challenge sets run once
        self.assertEqual(read(self.bundle / "protocols/relay_validation_gpu.json")["origin"], "live")
        self.assertNotIn("rf_model", read(self.bundle / "protocols/relay_validation_gpu.json")["inputs_sha256"])
        with self.assertRaises(ValueError):
            tool.prepare(self.bundle, self.archive, self.audit)

    def test_identity_extraction_does_not_parse_telemetry_or_truth(self):
        fake_archive = self.root / "ids-only.zip"
        audit = read(self.audit)
        with zipfile.ZipFile(fake_archive, "w") as z:
            for split, spec in audit["splits"].items():
                raw = b"".join(json.dumps({"sample_id": split + suffix, "messages": "NOT_TELEMETRY_JSON", "ground_truth": "POISON"}).encode()+b"\n" for suffix in ("_A", "_B"))
                z.writestr(spec["member"], raw)
                spec["sha256"] = hashlib.sha256(raw).hexdigest()
        audit["archive_sha256"] = digest(fake_archive)
        with patch.object(tool, "SPLITS", self.counts):
            ids = tool.partition_ids(fake_archive, audit)
        self.assertEqual(sum(map(len, ids.values())), 12)

    def test_archive_or_id_order_mismatch_refused_before_output(self):
        audit = read(self.audit); audit["splits"]["relay_test"]["ordered_sample_ids_sha256"] = "0"*64
        write_json(self.audit, audit)
        output = self.root / "invalid"
        with patch.object(tool, "SPLITS", self.counts), self.assertRaisesRegex(ValueError, "order/content"):
            tool.prepare(output, self.archive, self.audit, plan_path=self.plan_path, inputs=self.inputs)
        self.assertFalse(output.exists())

    def test_pending_evidence_refuses_freeze_without_creating_output(self):
        result = tool.readiness(self.bundle, self.receipt_path)
        self.assertEqual(result["status"], "pending")
        self.assertTrue(any("T10" in p for p in result["problems"]))
        output = self.root / "freeze"
        with self.assertRaisesRegex(ValueError, "Freeze refused"):
            tool.freeze(self.bundle, self.receipt_path, output)
        self.assertFalse(output.exists())

    def test_current_config_and_prepared_case_drift_refused(self):
        policy = read(self.policy); policy["theta_high"] = .65; write_json(self.policy, policy)
        with self.assertRaisesRegex(ValueError, "differs"):
            tool.verify_preparation(self.bundle)
        write_json(self.policy, read(tool.DEFAULTS["policy"]))
        write_json(self.bundle / "cases/relay_test.json", ["wrong"])
        with self.assertRaisesRegex(ValueError, "Prepared file changed"):
            tool.verify_preparation(self.bundle)

    def test_evidence_binding_budget_and_decisions_block_freeze(self):
        self.completed_evidence()
        self.assertEqual(tool.readiness(self.bundle, self.receipt_path)["status"], "ready")
        original = deepcopy(self.receipt)
        changes = (
            lambda r: r["T10"].update(sha256="0"*64),
            lambda r: r["T12"].update(estimated_gpu_hours=10),
            lambda r: r["T12"]["pilot_cases_per_method"].update(collaborative=9),
            lambda r: r["decisions"]["comparator_parity"].update(status="pending"),
        )
        for change in changes:
            altered = deepcopy(original); change(altered); write_json(self.receipt_path, altered)
            self.assertEqual(tool.readiness(self.bundle, self.receipt_path)["status"], "pending")
        altered = deepcopy(original); altered["configuration_sha256"] = "0"*64; write_json(self.receipt_path, altered)
        with self.assertRaisesRegex(ValueError, "different preparation"):
            tool.readiness(self.bundle, self.receipt_path)

    def test_incomplete_or_stale_validation_cannot_freeze(self):
        self.completed_evidence()
        run = Path(self.receipt["validation_runs"][1]["run_dir"])
        path = run / "run_manifest.json"; original = read(path)
        changed = deepcopy(original); changed["status"] = "incomplete"; write_json(path, changed)
        self.assertEqual(tool.readiness(self.bundle, self.receipt_path)["status"], "pending")
        write_json(path, original)
        scores = run / self.receipt["validation_runs"][1]["score_directory"]
        metrics = scores / "single_agent/rep_000/metrics.json"
        value = read(metrics); value["total_cases"] = 1; write_json(metrics, value)
        self.assertEqual(tool.readiness(self.bundle, self.receipt_path)["status"], "pending")

    def selection_bundle(self, base_path, name="selection"):
        """Synthetic selection record shaped like iov_diagnosis.select_policy output (no replay in this unit fixture)."""
        gpu = next(r for r in self.receipt["validation_runs"] if r["job_id"].endswith("_gpu"))
        run = read(Path(gpu["run_dir"]) / "run_manifest.json")
        folder = self.root / name; folder.mkdir()
        (folder / "base_policy.json").write_bytes(base_path.read_bytes())
        (folder / "selected_policy.json").write_bytes(self.policy.read_bytes())
        write_json(folder / "grid.json", [])
        write_json(folder / "selection.json", {
            "run_manifest_sha256": digest(Path(gpu["run_dir"]) / "run_manifest.json"), "run_protocol_sha256": run["protocol_sha256"],
            "run_id": run["run_id"], "split": "relay_validation",
            "declaration": read(self.bundle / "plan.json")["validation"]["policy_selection"],
            "base_policy_file_sha256": digest(folder / "base_policy.json"),
            "selected_policy_file_sha256": digest(folder / "selected_policy.json"),
            "grid_sha256": digest(folder / "grid.json"), "replay_consistency": {"cases": 2, "mismatches": 0}})
        return folder

    def test_policy_selection_binds_validation_run_to_selected_policy(self):
        base = self.root / "base_policy.json"
        write_json(base, {**read(self.policy), "theta_high": 0.25, "K_min": 0.2})  # tuned keys only
        self.completed_evidence(gpu_policy=base)
        report = tool.readiness(self.bundle, self.receipt_path)
        self.assertEqual(report["status"], "pending")  # a pre-selection run needs a selection record
        self.receipt["policy_selection_dir"] = str(self.selection_bundle(base))
        write_json(self.receipt_path, self.receipt)
        report = tool.readiness(self.bundle, self.receipt_path)
        self.assertEqual(report["status"], "ready", report["problems"])
        self.assertIn("policy_selection", report["evidence"]["validation"]["relay_validation_gpu"])
        # A selection that does not end at the prepared policy is refused.
        folder = Path(self.receipt["policy_selection_dir"])
        selected = folder / "selected_policy.json"; original = selected.read_bytes()
        write_json(selected, {**read(self.policy), "theta_high": 0.9})
        self.assertEqual(tool.readiness(self.bundle, self.receipt_path)["status"], "pending")
        selected.write_bytes(original)

    def test_policy_selection_cannot_change_rule_or_prompt_settings(self):
        base = self.root / "base_policy.json"
        write_json(base, {**read(self.policy), "weak_rssi_dbm": -95})  # changes prompts: not replay-tunable
        self.completed_evidence(gpu_policy=base)
        self.receipt["policy_selection_dir"] = str(self.selection_bundle(base))
        write_json(self.receipt_path, self.receipt)
        report = tool.readiness(self.bundle, self.receipt_path)
        self.assertEqual(report["status"], "pending")
        self.assertTrue(any("do not bind" in p for p in report["problems"]))

    def test_declared_case_sampling_is_seeded_ordered_and_label_free(self):
        plan = read(self.plan_path); plan["case_sampling"] = {"seed": 7, "sizes": {"relay_test": 1, "relay_validation": 1}}
        plan_path = self.root / "plan_sampled.json"; write_json(plan_path, plan)
        outputs = []
        for name in ("sampled_a", "sampled_b"):
            with patch.object(tool, "SPLITS", self.counts):
                manifest = tool.prepare(self.root / name, self.archive, self.audit, plan_path=plan_path, inputs=self.inputs)
            outputs.append((read(self.root / name / "cases/relay_test.json"), manifest))
        self.assertEqual(outputs[0][0], outputs[1][0])  # same seed, same subset
        self.assertEqual(len(outputs[0][0]), 1)
        self.assertEqual(len(read(self.root / "sampled_a/cases/easy_test.json")), 2)  # undeclared partitions stay whole
        self.assertEqual(outputs[0][1]["case_sampling"]["relay_test"]["partition_cases"], 2)
        job = next(j for j in outputs[0][1]["jobs"] if j["id"] == "relay_test_gpu")
        self.assertEqual(job["expected_predictions"], 1 * 3 * 3)
        plan["case_sampling"]["sizes"]["relay_test"] = 5
        write_json(plan_path, plan)
        with patch.object(tool, "SPLITS", self.counts), self.assertRaises(ValueError):
            tool.prepare(self.root / "too_many", self.archive, self.audit, plan_path=plan_path, inputs=self.inputs)

    def test_complete_synthetic_evidence_creates_exact_runner_compatible_markers(self):
        self.completed_evidence(include_failure=True)
        ref = self.receipt["validation_runs"][1]
        metrics = read(Path(ref["run_dir"]) / ref["score_directory"] / "single_agent/rep_000/metrics.json")
        self.assertEqual(metrics["failure_rate"]["numerator"], 1)  # Failed predictions remain in the complete validation batch.
        output = self.root / "freeze"
        self.assertEqual(tool.freeze(self.bundle, self.receipt_path, output)["status"], "ready")
        marker = output / "relay_test_cpu.json"
        self.assertEqual(read(marker)["protocol_sha256"], next(j["protocol_sha256"] for j in self.manifest["jobs"] if j["id"] == "relay_test_cpu"))
        self.assertEqual(len(read(output / "freeze_manifest.json")["jobs"]), 8)
        with patch("iov_diagnosis.batch.Executor.__init__", new=lambda executor, *a, **kw: self.fake_executor_init(executor, *a, **kw)), patch("iov_diagnosis.batch.Executor.predict", return_value={"execution_status": "completed", "diagnosis": "benign"}):
            result = run_batch(self.archive, "relay_test", read(self.bundle / "cases/relay_test.json"), list(tool.CPU), 1,
                               self.root / "test-run", policy_path=self.policy, threshold_path=self.inputs["threshold"],
                               rf_dir=self.inputs["rf"], freeze_path=marker)
        self.assertEqual(result["terminal_predictions"], 4)  # Synthetic test partition ONLY.
        with self.assertRaises(ValueError):
            tool.freeze(self.bundle, self.receipt_path, output)

    def test_cli_pending_check_and_refused_freeze(self):
        base = [sys.executable, "scripts/prepare_protocol.py"]
        args = ["--prepared", str(self.bundle), "--readiness", str(self.receipt_path)]
        check = subprocess.run(base+["check", *args], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(check.returncode, 2, check.stderr)
        output = self.root / "cli-freeze"
        refused = subprocess.run(base+["freeze", *args, "--output-dir", str(output)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
