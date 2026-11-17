"""ID-only preparation and freeze evidence gates, using synthetic archives only."""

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
from scripts.merge_protocol_runs import merge
from test_evidence import payload, record


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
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
        write_json(self.audit, {"status": "passed", "partitions_preserved": True, "archive_sha256": digest(self.archive), "splits": specs})
        self.bundle = self.root / "prepared"
        self.inputs = deepcopy(tool.DEFAULTS)
        self.policy = self.root / "policy.json"
        write_json(self.policy, read(self.inputs["policy"]))
        self.inputs["policy"] = self.policy
        with patch.object(tool, "SPLITS", self.counts):
            self.manifest = tool.prepare(self.bundle, self.archive, self.audit, inputs=self.inputs)
        self.receipt_path = self.root / "readiness.json"
        self.receipt = read(self.bundle / "readiness.template.json")
        write_json(self.receipt_path, self.receipt)

    def tearDown(self):
        self.temporary.cleanup()

    def fake_executor_init(self, executor, *args, **kwargs):
        executor.policy = read(self.policy)
        executor.workflow = read(tool.DEFAULTS["workflow"])

    def completed_evidence(self, include_failure=False):
        """Fabricated transport outputs are isolated to this temporary unit fixture."""
        self.receipt["operator"] = "synthetic unit-test operator"
        for task in ("T10", "T12"):
            path = self.root / (task + ".json")
            write_json(path, {"purpose": "synthetic unit fixture, NOT live acceptance"})
            self.receipt[task].update(status="passed", artifact=str(path), sha256=digest(path), conclusion="Synthetic test-only conclusion")
        self.receipt["T12"].update(estimated_gpu_hours=4., available_gpu_hours=5.,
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
                          policy_path=self.policy, environment_path=self.inputs["environment"] if job["group"] == "gpu" else None)
            score = score_batch(run_dir, self.archive)
            refs.append({"job_id": job["id"], "run_dir": str(run_dir), "score_directory": str(score.relative_to(run_dir))})
        self.receipt["validation_runs"] = refs
        write_json(self.receipt_path, self.receipt)

    def test_preparation_has_full_separate_id_lists_and_no_predictions_or_reference_content(self):
        self.assertEqual(self.manifest["status"], "prepared_not_frozen")
        self.assertEqual(len(self.manifest["jobs"]), 14)
        self.assertEqual(set(self.manifest["case_counts"]), set(SPLITS))
        for path in self.bundle.rglob("*.json"):
            text = path.read_text()
            self.assertNotIn("NEVER_EXPORT_REFERENCE_OR_TRUTH", text)
            self.assertNotIn('"ground_truth"', text)
        self.assertFalse(list(self.bundle.rglob("predictions.jsonl")))
        self.assertEqual(tool.verify_preparation(self.bundle), self.manifest)
        jobs = {j["id"]: j for j in self.manifest["jobs"]}
        self.assertEqual(jobs["medium_test_cpu"]["expected_predictions"], 4)
        self.assertEqual(jobs["medium_test_gpu_shard_000"]["expected_predictions"], 9)
        self.assertEqual(jobs["medium_test_gpu_shard_001"]["expected_predictions"], 9)
        self.assertEqual(read(self.bundle / "protocols/medium_validation_gpu.json")["origin"], "live")
        self.assertNotIn("rf_model", read(self.bundle / "protocols/medium_validation_gpu.json")["inputs_sha256"])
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
        audit = read(self.audit); audit["splits"]["medium_test"]["ordered_sample_ids_sha256"] = "0"*64
        write_json(self.audit, audit)
        output = self.root / "invalid"
        with patch.object(tool, "SPLITS", self.counts), self.assertRaisesRegex(ValueError, "order/content"):
            tool.prepare(output, self.archive, self.audit, inputs=self.inputs)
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
        policy = read(self.policy); policy["theta_high"] = .6; write_json(self.policy, policy)
        with self.assertRaisesRegex(ValueError, "differs"):
            tool.verify_preparation(self.bundle)
        write_json(self.policy, read(tool.DEFAULTS["policy"]))
        write_json(self.bundle / "cases/medium_test.json", ["wrong"])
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
            lambda r: r["decisions"]["b3_guidance_fairness"].update(status="pending"),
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

    def test_complete_synthetic_evidence_creates_exact_runner_compatible_markers(self):
        self.completed_evidence(include_failure=True)
        ref = self.receipt["validation_runs"][1]
        metrics = read(Path(ref["run_dir"]) / ref["score_directory"] / "single_agent/rep_000/metrics.json")
        self.assertEqual(metrics["failure_rate"]["numerator"], 1)  # Failed predictions remain in the complete validation batch.
        output = self.root / "freeze"
        self.assertEqual(tool.freeze(self.bundle, self.receipt_path, output)["status"], "ready")
        marker = output / "medium_test_cpu.json"
        self.assertEqual(read(marker)["protocol_sha256"], next(j["protocol_sha256"] for j in self.manifest["jobs"] if j["id"] == "medium_test_cpu"))
        self.assertEqual(len(read(output / "freeze_manifest.json")["jobs"]), 12)
        with patch("iov_diagnosis.batch.Executor.__init__", new=lambda executor, *a, **kw: self.fake_executor_init(executor, *a, **kw)), patch("iov_diagnosis.batch.Executor.predict", return_value={"execution_status": "completed", "diagnosis": "benign"}):
            result = run_batch(self.archive, "medium_test", read(self.bundle / "cases/medium_test.json"), list(tool.CPU), 1,
                               self.root / "test-run", policy_path=self.policy, freeze_path=marker)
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

    def test_shards_have_exact_ordered_union_and_secondary_scope(self):
        for group in self.manifest["groups"]:
            full = read(self.bundle / f"cases/{group['split']}.json")
            jobs = [next(j for j in self.manifest["jobs"] if j["id"] == name) for name in group["jobs"]]
            joined = [c for job in jobs for c in read(self.bundle / job["cases"])]
            self.assertEqual(joined, full)
            self.assertEqual(len(joined), len(set(joined)))
            if group["stage"] == "evaluation" and group["group"] == "gpu":
                self.assertEqual(len(jobs), 2)
                self.assertEqual(group["concurrency"], 2)
                self.assertEqual(group["repeats"], 3 if group["split"] == "medium_test" else 1)
                self.assertEqual(group["methods"], list(tool.METHODS[2:]) if group["split"] == "medium_test" else list(tool.METHODS[2:4]))

    def test_invalid_main_repeats_and_execution_contract_refused(self):
        plan = read(self.bundle / "plan.json")
        for mutate in (lambda p: p["evaluation"]["repetitions_by_split"].update(medium_test=1),
                       lambda p: p["execution"].update(ollama_num_parallel=1)):
            altered = deepcopy(plan); mutate(altered)
            with self.assertRaises(ValueError):
                tool.validate_plan(altered)

    def test_shard_list_drift_refused_even_if_file_hash_updated(self):
        path = self.bundle / "cases/shards/medium_test_gpu_shard_001.json"
        write_json(path, read(self.bundle / "cases/shards/medium_test_gpu_shard_000.json"))
        manifest = read(self.bundle / "preparation.json")
        manifest["files_sha256"][path.relative_to(self.bundle).as_posix()] = digest(path)
        write_json(self.bundle / "preparation.json", manifest)
        with self.assertRaisesRegex(ValueError, "Shard union/order"):
            tool.verify_preparation(self.bundle)

    def test_forecast_scales_with_scope_and_binds_timing_evidence(self):
        plan = read(self.bundle / "plan.json")
        ids = {s: read(self.bundle / f"cases/{s}.json") for s in SPLITS}
        jobs, _ = tool.job_specs(plan, ids)
        initial = tool.forecast(plan, jobs)
        plan["evaluation"]["repetitions_by_split"]["medium_test"] = 5
        expanded = tool.forecast(plan, tool.job_specs(plan, ids)[0])
        self.assertGreater(expanded["planned_gpu_hours"], initial["planned_gpu_hours"])
        self.assertEqual(initial["timing_sha256"], digest(ROOT / "artifacts/batch/T10_T12_live_acceptance.json"))

    def test_merge_implementation_is_bound_to_execution_identity(self):
        original = tool.digest
        def changed(path):
            return "0"*64 if Path(path).name == "merge_protocol_runs.py" else original(path)
        with patch.object(tool, "digest", side_effect=changed), self.assertRaisesRegex(ValueError, "Execution contract changed"):
            tool.verify_preparation(self.bundle)

    def prepare_frozen_shards(self):
        self.completed_evidence()
        frozen = self.root / "frozen-shards"
        tool.freeze(self.bundle, self.receipt_path, frozen)
        receipt = read(self.bundle / "receipts/medium_test_gpu.template.json")
        receipt["operator"] = "synthetic fixture operator"
        receipt["execution"].update(status="complete", restart_at_utc=read(frozen / "freeze_manifest.json")["frozen_at_utc"])
        log = self.root / "synthetic-server.log"; log.write_text("Synthetic test evidence only")
        receipt["execution"]["server_log"] = {"path": str(log), "sha256": digest(log)}
        for index, ref in enumerate(receipt["runs"]):
            job = next(j for j in self.manifest["jobs"] if j["id"] == ref["job_id"])
            directory = self.root / ref["job_id"]
            ref["run_dir"] = str(directory)
            diagnosis = "benign" if index == 0 else "malicious"
            with patch("iov_diagnosis.batch.Executor.__init__", new=lambda executor, *a, **kw: self.fake_executor_init(executor, *a, **kw)), patch(
                    "iov_diagnosis.batch.Executor.predict", return_value={"execution_status": "completed", "diagnosis": diagnosis}):
                run_batch(self.archive, job["split"], read(self.bundle / job["cases"]), job["methods"], job["repeats"], directory,
                          policy_path=self.policy, environment_path=self.inputs["environment"], freeze_path=frozen / (job["id"] + ".json"))
        path = self.root / "execution-receipt.json"; write_json(path, receipt)
        return frozen, path

    def test_merge_scores_full_split_instead_of_averaging_shard_f1(self):
        frozen, receipt = self.prepare_frozen_shards()
        out = self.root / "merged"
        command = [sys.executable, "scripts/merge_protocol_runs.py", "--prepared", str(self.bundle), "--freeze-dir", str(frozen),
                   "--receipt", str(receipt), "--output-dir", str(out), "--score"]
        checked = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        result = read(out / "merge_manifest.json")
        self.assertEqual(result["terminal_predictions"], 18)
        metrics = read(out / "single_agent/rep_000/metrics.json")
        self.assertEqual(metrics["total_cases"], 2)
        self.assertAlmostEqual(metrics["macro_f1"], (2/3)/3)
        self.assertNotAlmostEqual(metrics["macro_f1"], (1/3+0)/2)
        self.assertEqual(len(result["sources"]), 2)
        with self.assertRaises(ValueError):
            merge(self.bundle, frozen, receipt, out)

    def test_merge_refuses_missing_shard_or_wrong_server_contract(self):
        frozen, receipt = self.prepare_frozen_shards()
        original = read(receipt)
        for mutation in (lambda r: r["runs"].pop(), lambda r: r["execution"].update(concurrency=1),
                         lambda r: r["execution"]["server_log"].update(sha256="0"*64)):
            altered = deepcopy(original); mutation(altered); write_json(receipt, altered)
            output = self.root / "refused-merge"
            with self.assertRaises(ValueError):
                merge(self.bundle, frozen, receipt, output)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
