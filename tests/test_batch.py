"""Matched B3/ablation inputs and crash/resume/cost/accounting regressions."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import (Executor, expected_keys, hashed, key_for, protocol_for, read, registry, run_batch,
                                 shared_first_round, writer_lock)
import iov_diagnosis.batch as batch_module
from iov_diagnosis.batch_score import score_batch
from iov_diagnosis.data import DEFAULT_POLICY, DEFAULT_RF_DIR, DEFAULT_THRESHOLD, ROOT, parse_case
from iov_diagnosis.decision import load_policy, rule_checks
from iov_diagnosis.evidence import EVIDENCE_TOOLS
from iov_diagnosis.single import all_evidence, run_single
from iov_diagnosis.workflow import run_workflow
from test_evidence import CONTRACT, payload, record
from test_workflow import script_for
from test_specialists import supported_reports


class ComparatorTests(unittest.TestCase):
    def setUp(self):
        self.model = read(ROOT / "configs/diagnosis.json")
        self.config = read(ROOT / "configs/orchestration.json")
        self.policy = load_policy()
        self.case = parse_case(record(payload()), "relay_train", 1, CONTRACT)

    def test_single_has_exact_union_same_options_and_one_call(self):
        seen = []
        def transport(config, request):
            seen.append(deepcopy(request))
            return {"model": config["model"], "done": True, "message": {"role": "assistant", "thinking": "HIDDEN_THINKING",
                    "content": json.dumps({"diagnosis": "benign", "confidence": .9, "evidence_cited": [], "rationale": "Synthetic"})}}
        result = run_single(self.case, self.model, self.policy, self.config, transport, "mock")
        self.assertEqual((result["execution_status"], result["agent_calls"], result["tool_calls"]), ("completed", 1, 4))
        evidence = json.loads(seen[0]["messages"][1]["content"])
        for role, view in evidence["views"].items():
            self.assertEqual(view, EVIDENCE_TOOLS[role](self.case))
            # B3 receives exactly the comparisons each specialist receives (B15 parity).
            self.assertEqual(evidence["rule_checks"][role], rule_checks(view, role, self.policy))
        self.assertEqual(seen[0]["options"], self.model["options"])
        self.assertEqual(seen[0]["model"], self.model["model"])
        self.assertFalse(seen[0]["think"])
        self.assertNotIn("SECRET", seen[0]["messages"][1]["content"])
        self.assertNotIn("HIDDEN_THINKING", json.dumps(result))
        self.assertIsNone(result["prompt_tokens"])

    def test_single_invalid_report_fails_without_retry_or_penalty(self):
        calls = []
        def transport(config, request):
            calls.append(request)
            return {"done": True, "message": {"role": "assistant", "content": "bad"}}
        result = run_single(self.case, self.model, self.policy, self.config, transport, "mock")
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["execution_status"], "invalid_report")
        self.assertIsNone(result["diagnosis"])
        self.assertEqual(result["simulated_ledger_event"]["reputation_loss"], "0")

    def test_verifier_off_neutral_weights_no_correction_and_debate_guard_retained(self):
        from iov_diagnosis.collaborate import scripted_transport
        script = script_for()
        script["first"]["link"]["report"]["evidence_cited"][0]["field"] = "not_in_view"
        revised = supported_reports()["link"]; revised["score"] = .2
        revised["evidence_cited"][0]["field"] = "not_in_view"
        script["debate"] = {"link": {"report": revised}}
        off = run_workflow(self.case, self.model, self.policy, self.config, scripted_transport(script, self.model), "mock", verifier_enabled=False)
        self.assertEqual(off["corrections"], [])
        self.assertEqual(off["verified_reports"]["link"]["verification"], 1.)
        self.assertTrue(off["verified_reports"]["link"]["assessed"])
        self.assertEqual(off["reports"]["link"]["score"], .1)
        self.assertFalse(next(r for r in off["revisions"] if r["role"] == "link")["accepted"])
        for a in off["attempts"]:
            if a["phase"] == "debate":
                peers = json.loads(a["trace"]["request"]["messages"][1]["content"])["orchestration_context"]["peers"]
                self.assertTrue(all(p["passed_citations"] == [] for p in peers))
        script["first"]["link"]["report"]["coverage"] = .5
        bad = run_workflow(self.case, self.model, self.policy, self.config, scripted_transport(script, self.model), "mock", verifier_enabled=False)
        self.assertEqual(bad["execution_status"], "failed")
        self.assertEqual(bad["agent_calls"], 4)


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.archive, self.spec = self.root / "data.zip", self.root / "mock.json"
        self.cases = ["CASE_A", "CASE_B"]
        with zipfile.ZipFile(self.archive, "w") as z:
            rows = []
            for name in self.cases:
                row = record(payload()); row["sample_id"] = name
                row["ground_truth"] = {"true_behavior": "honest_normal"}
                rows.append(json.dumps(row))
            z.writestr("Monitoring-Dataset/relay_train_sft.jsonl", "\n".join(rows)+"\n")
            z.writestr("Monitoring-Dataset/relay_test_sft.jsonl", "\n".join(rows)+"\n")
        write_json(self.spec, {"version": 1, "origin": "synthetic", "cases": {name: {
            "collaborative": script_for(), "single": {"diagnosis": "benign", "confidence": .9, "evidence_cited": [], "rationale": "Synthetic"}}
            for name in self.cases}})
        self.output = self.root / "run"
        # These tests define sequential behaviour; parallel behaviour is tested explicitly with pooled().
        sequential = patch("iov_diagnosis.batch.registry", return_value=dict(registry(), concurrency=1))
        sequential.start()
        self.addCleanup(sequential.stop)

    def tearDown(self):
        self.temporary.cleanup()

    def run_batch(self, methods=("threshold", "single_agent", "collaborative", "verifier_off"), repeats=1, **kwargs):
        return run_batch(self.archive, "relay_train", self.cases, list(methods), repeats, self.output, mock_path=self.spec, **kwargs)

    def test_matched_repeats_cpu_once_resume_and_separate_score(self):
        first = self.run_batch(repeats=2, max_new=3)
        self.assertEqual(first["status"], "incomplete")
        old = {p.name: p.read_bytes() for p in (self.output / "records").glob("*.json")}
        final = self.run_batch(repeats=2, resume=True)
        self.assertEqual(final["expected_predictions"], 14)
        self.assertEqual(final["terminal_predictions"], 14)
        self.assertEqual(final["failed_predictions"], 0)
        for name, data in old.items(): self.assertEqual((self.output / "records" / name).read_bytes(), data)
        with patch.object(Executor, "predict", side_effect=AssertionError("Committed work must not rerun")):
            again = self.run_batch(repeats=2, resume=True)
        self.assertEqual(again["terminal_predictions"], 14)
        score = score_batch(self.output, self.archive)
        self.assertEqual(len(read(score / "summary.json")), 7)
        self.assertEqual(read(score / "single_agent/rep_001/metrics.json")["accuracy"]["value"], 1.)
        self.assertIn("mock integration", read(score / "single_agent/rep_001/metrics.json")["purpose"])

    def test_failed_terminal_is_retained_and_not_retried(self):
        spec = read(self.spec); spec["cases"]["CASE_A"]["single"] = {"bad": True}; write_json(self.spec, spec)
        final = self.run_batch(methods=("single_agent",))
        self.assertEqual(final["failed_predictions"], 1)
        with patch.object(Executor, "predict", side_effect=AssertionError("No silent retry")):
            self.run_batch(methods=("single_agent",), resume=True)
        metrics = read(score_batch(self.output, self.archive) / "single_agent/rep_000/metrics.json")
        self.assertEqual(metrics["failure_rate"]["numerator"], 1)
        self.assertEqual(metrics["total_cases"], 2)

    def test_crash_after_outcome_recovers_without_reexecution(self):
        with patch("iov_diagnosis.batch.commit_terminal", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_batch(methods=("threshold",))
        calls, original = [], Executor.predict
        def counted(executor, case, method, sink):
            calls.append(case.case_id)
            return original(executor, case, method, sink)
        with patch.object(Executor, "predict", new=counted):
            completed = self.run_batch(methods=("threshold",), resume=True)
        self.assertEqual(calls, ["CASE_B"])
        self.assertEqual(completed["terminal_predictions"], 2)
        self.assertEqual(completed["failed_predictions"], 0)
        self.assertEqual(len(list((self.output / "cases").glob("*/attempt_*"))), 2)

    def test_inflight_crash_becomes_interrupted_not_new_budget(self):
        with patch.object(Executor, "predict", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_batch(methods=("threshold",))
        done = self.run_batch(methods=("threshold",), resume=True)
        self.assertEqual(done["failed_predictions"], 1)
        statuses = [read(p)["execution_status"] for p in (self.output / "records").glob("*.json")]
        self.assertIn("interrupted", statuses)
        self.assertTrue(all(read(p)["origin"] == "deterministic" for p in (self.output / "records").glob("*.json")))
        self.assertEqual(len(list((self.output / "cases").glob("*/attempt_*"))), 2)
        metrics = read(score_batch(self.output, self.archive) / "threshold/rep_000/metrics.json")
        self.assertEqual(metrics["failure_reasons"]["interrupted"], 1)

    def test_config_origin_or_case_drift_rejects_resume(self):
        self.run_batch(methods=("threshold",), max_new=1)
        config = read(DEFAULT_POLICY); config["theta_high"] = .65
        path = self.root / "policy.json"; write_json(path, config)
        with self.assertRaisesRegex(ValueError, "identical protocol"):
            self.run_batch(methods=("threshold",), resume=True, policy_path=path)
        with self.assertRaises(ValueError):
            run_batch(self.archive, "relay_train", list(reversed(self.cases)), ["threshold"], 1, self.output, resume=True, mock_path=self.spec)
        with self.assertRaises(ValueError):
            run_batch(self.archive, "relay_train", self.cases, ["threshold"], 1, self.output, resume=True)

    def test_tampered_record_and_trace_are_rejected(self):
        self.run_batch(methods=("threshold",))
        path = next((self.output / "records").glob("*.json")); record = read(path)
        record["diagnosis"] = "benign" if record["diagnosis"] == "malicious" else "malicious"; write_json(path, record)
        with self.assertRaisesRegex(ValueError, "hash mismatch|disagreement"):
            self.run_batch(methods=("threshold",), resume=True)
        with self.assertRaises(ValueError):
            score_batch(self.output, self.archive)

    def test_test_split_requires_matching_freeze_before_loading(self):
        with patch("iov_diagnosis.batch.iter_cases", side_effect=AssertionError("No test data before freeze")):
            with self.assertRaisesRegex(ValueError, "frozen protocol"):
                run_batch(self.archive, "relay_test", self.cases, ["threshold"], 1, self.output)
        protocol = protocol_for(self.archive, "relay_test", self.cases, ["threshold"], 1,
            ROOT/"configs/diagnosis.json", ROOT/"configs/orchestration.json", DEFAULT_POLICY,
            DEFAULT_THRESHOLD, DEFAULT_RF_DIR, None, None)
        freeze = self.root / "freeze.json"; write_json(freeze, {"version": 1, "status": "frozen", "protocol_sha256": hashed(protocol)})
        done = run_batch(self.archive, "relay_test", self.cases, ["threshold"], 1, self.output, freeze_path=freeze)
        self.assertEqual(done["terminal_predictions"], 2)  # Synthetic test-named fixture only.

    def test_partial_scoring_retains_missing_predictions_in_denominators(self):
        self.run_batch(methods=("threshold",), max_new=1)
        metrics = read(score_batch(self.output, self.archive) / "threshold/rep_000/metrics.json")
        self.assertEqual(metrics["total_cases"], 2)
        self.assertEqual(metrics["failure_reasons"]["missing_prediction"], 1)
        self.assertEqual(metrics["batch_status"], "incomplete")

    def test_local_timeout_halts_batch_before_next_key(self):
        def timeout(executor, case, method, sink):
            result = {"execution_status": "case_timeout", "diagnosis": None, "agent_calls": 1,
                      "tool_calls": 4, "runtime_s": .1, "prompt_tokens": None, "completion_tokens": None,
                      "budget": {"local_wait_expired": True}}
            sink(result)
            return result
        with patch.object(Executor, "predict", new=timeout):
            stopped = self.run_batch(methods=("single_agent",))
        self.assertEqual(stopped["status"], "incomplete")
        self.assertEqual(stopped["terminal_predictions"], 1)
        self.assertEqual(stopped["stop_reason"], "remote_state_unknown_after_timeout")
        resumed = self.run_batch(methods=("single_agent",), resume=True)
        self.assertEqual(resumed["terminal_predictions"], 2)
        self.assertEqual(resumed["failed_predictions"], 1)

    def test_lock_excludes_second_writer_and_duplicate_cases_rejected(self):
        self.output.mkdir()
        with writer_lock(self.output):
            with self.assertRaises(ValueError):
                with writer_lock(self.output): pass
        with self.assertRaises(ValueError):
            run_batch(self.archive, "relay_train", ["CASE_A", "CASE_A"], ["threshold"], 1, self.output)

    def test_cli_partial_resume_and_score(self):
        cases = self.root / "cases.json"; write_json(cases, self.cases)
        command = [sys.executable, "-m", "iov_diagnosis.batch", "--archive", str(self.archive), "--cases", str(cases),
                   "--methods", "threshold", "single_agent", "--mock-spec", str(self.spec), "--output-dir", str(self.output)]
        partial = subprocess.run(command+["--max-new", "1"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(partial.returncode, 2, partial.stderr)
        completed = subprocess.run(command+["--resume"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        score = subprocess.run([sys.executable, "-m", "iov_diagnosis.batch_score", "--archive", str(self.archive), "--run-dir", str(self.output)],
                               cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(score.returncode, 0, score.stderr)

    def pooled(self, concurrency):
        value = dict(registry(), concurrency=concurrency)
        return patch("iov_diagnosis.batch.registry", return_value=value)

    @staticmethod
    def comparable(folder):
        rows = {}
        for path in (folder / "records").glob("*.json"):
            r = read(path)
            rows[(r["case_id"], r["method"], r["repetition"])] = (r["execution_status"], r["diagnosis"], r["agent_calls"],
                                                                r["tool_calls"], r.get("shared_first_round_calls"))
        return rows

    def test_pool_matches_sequential_and_binds_concurrency(self):
        methods = ("threshold", "single_agent", "collaborative", "verifier_off")
        sequential = self.run_batch(methods=methods, repeats=2)
        expected = self.comparable(self.output)
        self.output = self.root / "pooled"
        with self.pooled(3):
            pooled = self.run_batch(methods=methods, repeats=2)
        self.assertEqual(pooled["status"], "complete")
        self.assertEqual(self.comparable(self.output), expected)
        self.assertEqual((sequential["protocol"]["concurrency"], pooled["protocol"]["concurrency"]), (1, 3))
        self.assertNotEqual(sequential["protocol_sha256"], pooled["protocol_sha256"])
        self.assertEqual(len(list((self.output / "cases").glob("*/attempt_*"))), pooled["expected_predictions"])

    def test_verifier_off_reuses_collaborative_first_round_only(self):
        final = self.run_batch(methods=("collaborative", "verifier_off"), repeats=2)
        self.assertEqual(final["failed_predictions"], 0)
        for path in (self.output / "records").glob("*.json"):
            r = read(path)
            if r["method"] == "verifier_off":
                self.assertEqual(r["shared_first_round_calls"], 4)
                self.assertGreater(r["agent_calls"], 0)
            else:
                self.assertNotIn("shared_first_round_calls", r)
        # Without collaborative in the batch there is nothing to reuse.
        self.output = self.root / "alone"
        alone = self.run_batch(methods=("verifier_off",))
        self.assertTrue(all("shared_first_round_calls" not in read(p) for p in (self.output / "records").glob("*.json")))
        self.assertTrue(all(read(p)["first_round_source"] == "independent" for p in (self.output / "records").glob("*.json")))
        self.assertEqual(alone["failed_predictions"], 0)

    def test_triaged_windows_make_no_calls_and_verifier_off_needs_no_shared_round(self):
        policy = read(Path(os.environ["IOV_DECISION_POLICY"])); policy["negligible_loss_fraction"] = 0.7
        policy_path = self.root / "policy.json"; write_json(policy_path, policy)
        final = self.run_batch(methods=("collaborative", "verifier_off"), policy_path=policy_path)
        self.assertEqual(final["failed_predictions"], 0)
        for r in map(read, (self.output / "records").glob("*.json")):
            self.assertEqual((r["diagnosis"], r["agent_calls"]), ("benign", 0))
            if r["method"] == "verifier_off":
                self.assertEqual(r["first_round_source"], "triaged_no_calls")

    def collaborative_trace(self, case_id="CASE_A", repetition=0):
        key = key_for("relay_train", case_id, "collaborative", repetition)
        return read(self.output / "cases" / key / "attempt_000001" / "trace.json")

    def records_by(self, method):
        return {(r["case_id"], r["repetition"]): r for r in map(read, (self.output / "records").glob("*.json")) if r["method"] == method}

    def test_shared_first_round_survives_restart_and_debits_original_time(self):
        for pooled in (1, 2):
            self.output = self.root / f"restart{pooled}"
            with self.pooled(pooled):
                first = self.run_batch(methods=("collaborative", "verifier_off"), repeats=2, max_new=1)
                self.assertEqual(first["terminal_predictions"], 1)
                final = self.run_batch(methods=("collaborative", "verifier_off"), repeats=2, resume=True)
            self.assertEqual((final["terminal_predictions"], final["failed_predictions"]), (8, 0))
            for (case_id, rep), r in self.records_by("verifier_off").items():
                trace = self.collaborative_trace(case_id, rep)
                first_round = [a["trace"] for a in trace["attempts"] if a["phase"] == "first"]
                self.assertEqual(trace["attempts"][0]["trace"]["trace_version"], 2)
                self.assertTrue(all(isinstance(t["response_content"], str) for t in first_round))
                self.assertNotIn("thinking", json.dumps(first_round))
                self.assertEqual((r["first_round_source"], r["shared_first_round_calls"]), ("shared", 4))
                self.assertAlmostEqual(r["reused_debit_s"], sum(t["runtime_s"] for t in first_round))
                self.assertAlmostEqual(r["effective_runtime_s"], r["runtime_s"] + r["reused_debit_s"])

    def test_incomplete_collaborative_first_round_fails_verifier_off_without_fallback(self):
        spec = read(self.spec)
        spec["cases"]["CASE_A"]["collaborative"]["first"]["mobility"] = {"error": "service_error"}
        write_json(self.spec, spec)
        calls = []
        original = batch_module.run_workflow
        def counted(*args, **kwargs):
            calls.append(kwargs.get("verifier_enabled"))
            return original(*args, **kwargs)
        with patch("iov_diagnosis.batch.run_workflow", new=counted):
            final = self.run_batch(methods=("collaborative", "verifier_off"))
        off = self.records_by("verifier_off")
        self.assertEqual(off[("CASE_A", 0)]["execution_status"], "shared_first_round_unavailable")
        self.assertEqual((off[("CASE_A", 0)]["agent_calls"], off[("CASE_A", 0)]["diagnosis"]), (0, None))
        self.assertEqual(off[("CASE_B", 0)]["execution_status"], "completed")
        self.assertEqual(calls.count(False), 1)  # only CASE_B's verifier_off ran a workflow
        self.assertEqual(final["terminal_predictions"], 4)
        metrics = read(score_batch(self.output, self.archive) / "verifier_off/rep_000/metrics.json")
        self.assertEqual(metrics["total_cases"], 2)
        self.assertEqual(metrics["failure_reasons"]["shared_first_round_unavailable"], 1)

    def test_shared_first_round_eligibility_is_transport_level_and_integrity_checked(self):
        spec = read(self.spec)
        bad = deepcopy(spec["cases"]["CASE_A"]["collaborative"]["first"]["link"]["report"]); bad["score"] = "not a number"
        spec["cases"]["CASE_A"]["collaborative"]["first"]["link"] = {"report": bad}
        write_json(self.spec, spec)
        self.run_batch(methods=("collaborative",))
        # An invalid but complete report is still a shared response; verifier_off judges it itself.
        self.assertIsNotNone(shared_first_round(self.output, "relay_train", "CASE_A", 0))
        self.assertIsNone(shared_first_round(self.output, "relay_train", "CASE_A", 1))
        key = key_for("relay_train", "CASE_A", "collaborative", 0)
        trace_path = self.output / "cases" / key / "attempt_000001" / "trace.json"
        trace = read(trace_path)
        legacy = deepcopy(trace)
        for a in legacy["attempts"]:
            a["trace"].pop("response_content", None)
        write_json(trace_path, legacy)
        self.assertIsNone(shared_first_round(self.output, "relay_train", "CASE_A", 0))  # hash mismatch
        record_path = self.output / "records" / (key + ".json")
        record = read(record_path); record["trace_sha256"] = batch_module.digest(trace_path); write_json(record_path, record)
        self.assertIsNone(shared_first_round(self.output, "relay_train", "CASE_A", 0))  # version 1 trace: not replayable

    def test_mismatched_request_and_deadline_debit(self):
        original = batch_module.shared_first_round
        def altered(field, value):
            def wrapped(*args):
                shared = original(*args)
                if shared:
                    for item in shared.values():
                        item[field] = value
                return shared
            return wrapped
        with patch("iov_diagnosis.batch.shared_first_round", new=altered("request_sha256", "0" * 64)):
            self.run_batch(methods=("collaborative", "verifier_off"))
        off = self.records_by("verifier_off")
        self.assertTrue(all(r["execution_status"] == "shared_first_round_mismatch" and r["diagnosis"] is None for r in off.values()))
        self.output = self.root / "debit"
        with patch("iov_diagnosis.batch.shared_first_round", new=altered("runtime_s", 1000.)):
            self.run_batch(methods=("collaborative", "verifier_off"))
        off = self.records_by("verifier_off")
        self.assertTrue(all(r["execution_status"] == "case_timeout" for r in off.values()))
        self.assertTrue(all(r["reused_debit_s"] == 1000. and r["runtime_s"] < 60 for r in off.values()))

    def test_pool_inflight_crash_interrupts_running_keys_without_reexecution(self):
        with self.pooled(2):
            with patch.object(Executor, "predict", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.run_batch(methods=("threshold",))
            with patch.object(Executor, "predict", side_effect=AssertionError("Interrupted work must not rerun")):
                done = self.run_batch(methods=("threshold",), resume=True)
        statuses = [read(p)["execution_status"] for p in (self.output / "records").glob("*.json")]
        self.assertEqual(done["terminal_predictions"], 2)
        self.assertEqual(statuses.count("interrupted"), 2)  # both keys were in flight at concurrency 2
        self.assertEqual(len(list((self.output / "cases").glob("*/attempt_*"))), 2)

    def test_atomic_write_survives_a_briefly_open_destination(self):
        # A Windows reader holding the destination makes os.replace raise PermissionError.
        from iov_diagnosis import artifacts
        target = self.root / "held.json"
        write_json(target, {"v": 1})
        real, failures = artifacts.os.replace, []
        def flaky(source, destination):
            if len(failures) < 3:
                failures.append(destination)
                raise PermissionError("sharing violation")
            return real(source, destination)
        with patch.object(artifacts.os, "replace", new=flaky), patch.object(artifacts.time, "sleep"):
            write_json(target, {"v": 2})
        self.assertEqual((read(target), len(failures)), ({"v": 2}, 3))
        with patch.object(artifacts.os, "replace", side_effect=PermissionError("held")), patch.object(artifacts.time, "sleep"):
            with self.assertRaises(PermissionError):
                write_json(target, {"v": 3})
        self.assertEqual(read(target), {"v": 2})
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith("tmp")], [])

    def test_verifier_off_before_collaborative_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "precede"):
            self.run_batch(methods=("verifier_off", "collaborative"))

    def test_pool_partial_resume_and_timeout_drain(self):
        with self.pooled(2):
            first = self.run_batch(repeats=2, max_new=5)
            self.assertEqual((first["status"], first["terminal_predictions"]), ("incomplete", 5))
            old = {p.name: p.read_bytes() for p in (self.output / "records").glob("*.json")}
            final = self.run_batch(repeats=2, resume=True)
        self.assertEqual((final["terminal_predictions"], final["failed_predictions"]), (14, 0))
        for name, data in old.items(): self.assertEqual((self.output / "records" / name).read_bytes(), data)
        self.assertEqual(len(list((self.output / "cases").glob("*/attempt_*"))), 14)

        def timeout(executor, case, method, sink):
            result = {"execution_status": "case_timeout", "diagnosis": None, "agent_calls": 1, "tool_calls": 4, "runtime_s": .1,
                      "prompt_tokens": None, "completion_tokens": None, "budget": {"local_wait_expired": True}}
            sink(result)
            return result
        self.output = self.root / "timeout"
        with self.pooled(2), patch.object(Executor, "predict", new=timeout):
            stopped = self.run_batch(methods=("single_agent",), repeats=3)
        self.assertEqual(stopped["stop_reason"], "remote_state_unknown_after_timeout")
        self.assertLessEqual(stopped["terminal_predictions"], 2)
        self.assertEqual(stopped["status"], "incomplete")


if __name__ == "__main__":
    unittest.main()
