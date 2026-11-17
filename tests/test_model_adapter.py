"""T05 contract and transport tests; no real LLM or GPU is used."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import io
from http.client import IncompleteRead
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import zipfile

from iov_diagnosis.data import ROOT, EvidenceCase, parse_case
from iov_diagnosis.decision import load_policy
from iov_diagnosis.diagnose import build_request, run_case
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS
from iov_diagnosis.ollama import ModelError, http_chat, strict_json, validate_config
from test_evidence import CONTRACT, payload, record


def response(report):
    return {"model": "qwen3.5:9b", "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(report), "thinking": "THINKING_SECRET"},
            "prompt_eval_count": 100, "eval_count": 60}


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "configs/diagnosis.json").read_text())
        self.policy = load_policy()
        self.case = parse_case(record(payload()), "relay_train", 1, CONTRACT)

    def report(self, role="congestion", coverage=1.):
        return {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": 0., "confidence": 0.,
                "coverage": coverage, "evidence_cited": [], "abstain": True, "rationale": "Synthetic test report."}

    def run_report(self, report, **kwargs):
        return run_case(self.case, "congestion", self.config, self.policy,
                        transport=lambda c, p: response(report), origin="mock", **kwargs)

    def test_all_roles_scoped_requests_and_structured_reports(self):
        for role in EVIDENCE_TOOLS:
            seen = []
            def transport(config, request):
                seen.append(request)
                return response(self.report(role))
            result = run_case(self.case, role, self.config, self.policy, transport, "mock")
            self.assertEqual(result["execution_status"], "completed")
            self.assertEqual((result["tool_calls"], result["agent_calls"]), (1, 1))
            request = seen[0]
            self.assertFalse(request["think"])
            self.assertFalse(request["stream"])
            self.assertEqual(request["format"]["properties"]["agent"]["const"], role)
            self.assertEqual(request["format"]["properties"]["cause"]["const"], CAUSE_BY_ROLE[role])
            user = json.loads(request["messages"][1]["content"])
            self.assertEqual(user["view"]["role"], role)
            self.assertEqual(user["view"]["loss_summary"], EVIDENCE_TOOLS[role](self.case)["loss_summary"])
            self.assertNotIn("SECRET", request["messages"][1]["content"])
            self.assertNotIn("THINKING_SECRET", json.dumps(result))
            self.assertIsNone(result["final_relay_verdict"])

    def test_supported_own_view_citation_is_checked(self):
        report = self.report()
        report.update(score=.85, confidence=.9, abstain=False, evidence_cited=[{
            "field": "raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean",
            "value": 97., "supports": "congestion", "stance": "supports"}])
        result = self.run_report(report)
        self.assertTrue(result["verification"]["assessed"])
        self.assertEqual(result["verification"]["verification"], 1.)

    def test_wrong_schema_role_coverage_nonfinite_and_duplicate_keys_fail(self):
        invalid = [self.report("link"), {**self.report(), "coverage": .5}, {**self.report(), "scores": {}},
                   {**self.report(), "score": float("nan")}]
        for report in invalid:
            self.assertIn(self.run_report(report)["execution_status"], ("invalid_report", "invalid_service_response"))
        for content in ("not json", '{"agent":"congestion","agent":"link"}', '{"score": NaN}'):
            r = response(self.report()); r["message"]["content"] = content
            result = run_case(self.case, "congestion", self.config, self.policy, lambda c,p: r, "mock")
            self.assertEqual(result["execution_status"], "invalid_report")
            self.assertIsNone(result["report"])

    def test_usage_missing_stays_unknown_and_truncation_preserves_measured_usage(self):
        r = response(self.report())
        del r["prompt_eval_count"]; del r["eval_count"]
        result = run_case(self.case, "congestion", self.config, self.policy, lambda c,p:r, "mock")
        self.assertIsNone(result["prompt_tokens"])
        self.assertIsNone(result["completion_tokens"])
        for overrides in ({"done": False}, {"done_reason": "length"}, {"eval_count": 1025}):
            r = {**response(self.report()), **overrides}
            result = run_case(self.case, "congestion", self.config, self.policy, lambda c,p:r, "mock")
            self.assertEqual(result["execution_status"], "output_limit")
            self.assertEqual(result["prompt_tokens"], 100)
            self.assertIsNone(result["report"])

    def test_byte_limits_and_invalid_input_do_not_fake_reports(self):
        for key, limit, status, calls in (("max_request_bytes", 10, "input_limit", 0), ("max_response_bytes", 10, "response_limit", 1)):
            config = {**self.config, key: limit}
            result = run_case(self.case, "congestion", config, self.policy, lambda c,p:response(self.report()), "mock")
            self.assertEqual((result["execution_status"], result["agent_calls"]), (status, calls))
        bad = EvidenceCase("bad", "relay_train", 1, "invalid_input")
        result = run_case(bad, "congestion", self.config, self.policy, lambda c,p: self.fail("Model must not be called"), "mock")
        self.assertEqual(result["execution_status"], "invalid_input")
        self.assertEqual(result["agent_calls"], 0)

    def test_no_causal_data_requires_neutral_abstention(self):
        telemetry = payload(); telemetry["raw_sources"] = {}
        case = parse_case(record(telemetry), "relay_train", 1, CONTRACT)
        for report, status in ((self.report(coverage=0), "completed"), ({**self.report(coverage=0), "abstain": False}, "invalid_report")):
            result = run_case(case, "congestion", self.config, self.policy, lambda c,p:response(report), "mock")
            self.assertEqual(result["execution_status"], status)

    def test_transport_failure_has_durable_checkpoints_and_no_retry(self):
        for status in ("timeout", "service_unavailable", "model_unavailable"):
            checkpoints, calls = [], []
            def transport(config, request):
                calls.append(request)
                raise ModelError(status, "Synthetic service failure")
            result = run_case(self.case, "congestion", self.config, self.policy, transport, "mock",
                              lambda trace: checkpoints.append(deepcopy(trace)))
            self.assertEqual(len(calls), 1)
            self.assertEqual(checkpoints[-1]["execution_status"], status)
            self.assertEqual(result["execution_status"], status)
            self.assertIsNone(result["report"])

    def test_http_payload_and_connection_failure_classification(self):
        request = build_request(EVIDENCE_TOOLS["congestion"](self.case), "congestion", self.config)
        self.assertIn("Citation rules for congestion", request["messages"][0]["content"])
        self.assertIn(">= 70%", request["messages"][0]["content"])
        self.assertNotIn("$RULES", request["messages"][0]["content"])
        with patch("iov_diagnosis.ollama.urlopen", return_value=io.BytesIO(json.dumps(response(self.report())).encode())) as opened:
            self.assertTrue(http_chat(self.config, request)["done"])
            sent = opened.call_args.args[0]
            self.assertEqual(sent.full_url, self.config["base_url"] + "/api/chat")
            self.assertEqual(json.loads(sent.data)["format"], request["format"])
            self.assertEqual(opened.call_args.kwargs["timeout"], 120)
        errors = [(socket.timeout(), "timeout"), (URLError("offline"), "service_unavailable"),
                  (IncompleteRead(b"partial", 100), "service_unavailable"),
                  (HTTPError("url", 404, "not found", {}, None), "model_unavailable"),
                  (HTTPError("url", 500, "bad", {}, None), "service_error")]
        for error, status in errors:
            with patch("iov_diagnosis.ollama.urlopen", side_effect=error):
                with self.assertRaises(ModelError) as raised:
                    http_chat(self.config, request)
                self.assertEqual(raised.exception.status, status)
        for raw, status in ((b"not json", "invalid_service_response"), (b"x"*11, "response_limit")):
            config = {**self.config, "max_response_bytes": 10} if status == "response_limit" else self.config
            with patch("iov_diagnosis.ollama.urlopen", return_value=io.BytesIO(raw)):
                with self.assertRaises(ModelError) as raised:
                    http_chat(config, request)
                self.assertEqual(raised.exception.status, status)

    def test_invalid_configuration_is_rejected(self):
        for overrides in ({"think": True}, {"max_calls": 2}, {"timeout_s": -1},
                          {"base_url": "http://user:password@localhost:11434"}, {"base_url": 42},
                          {"base_url": "http://localhost:99999"}, {"version": True}, {"unknown": 1}):
            with self.assertRaises(ValueError):
                validate_config({**self.config, **overrides})

    def test_returned_model_mismatch_and_bad_usage_are_failures(self):
        for overrides, expected in (({"model": "different-model"}, "model_mismatch"),
                                    ({"eval_count": -1}, "invalid_service_response"),
                                    ({"prompt_eval_count": True}, "invalid_service_response")):
            r = {**response(self.report()), **overrides}
            result = run_case(self.case, "congestion", self.config, self.policy, lambda c,p:r, "mock")
            self.assertEqual(result["execution_status"], expected)

    def test_cli_mock_success_failure_and_output_preservation(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            archive = folder / "data.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Monitoring-Dataset/relay_train_sft.jsonl", json.dumps(record(payload())) + "\n")
            fixture = folder / "response.json"
            fixture.write_text(json.dumps(response(self.report())))
            command = [sys.executable, "-m", "iov_diagnosis.diagnose", "--archive", str(archive), "--case-id", "CASE_SECRET",
                       "--mock-response", str(fixture), "--output-dir", str(folder / "success")]
            done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            trace = json.loads((folder / "success/trace.json").read_text())
            self.assertEqual((trace["origin"], trace["execution_status"]), ("mock", "completed"))
            self.assertNotIn("THINKING_SECRET", json.dumps(trace))
            self.assertEqual(subprocess.run(command, cwd=ROOT, capture_output=True).returncode, 1)
            bad = response(self.report()); bad["message"]["content"] = "malformed"
            fixture.write_text(json.dumps(bad))
            command[-1] = str(folder / "failure")
            failed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(failed.returncode, 1)
            trace = json.loads((folder / "failure/trace.json").read_text())
            self.assertEqual(trace["execution_status"], "invalid_report")
            self.assertEqual(trace["agent_calls"], 1)
            replay = [sys.executable, "-m", "iov_diagnosis.review", "--archive", str(archive),
                      "--case-id", "CASE_SECRET", "--reports", str(folder / "failure/reports.json"),
                      "--output", str(folder / "review.json")]
            rejected = subprocess.run(replay, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 1)
            self.assertIn("failed specialist execution", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
