"""T27 OpenRouter transport, preflight and runner tests; no network, key or real model is used."""

from copy import deepcopy
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import zipfile

from iov_diagnosis.data import ROOT, parse_case
from iov_diagnosis.decision import load_policy
from iov_diagnosis.diagnose import build_request, digest, run_case
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS
from iov_diagnosis.ollama import ModelError, validate_config
from iov_diagnosis.single import run_single
from iov_diagnosis.workflow import run_workflow
from iov_diagnosis import batch as base_batch
from iov_diagnosis.batch import METHODS, read
from iov_openrouter import batch as api_batch, check, compare as api_compare, merge as api_merge, run
from iov_openrouter.transport import (CHAT_URL, NoRedirect, OpenRouterTransport, load_key, read_log,
                                      summarize_log, translate_request, validate_routing)
from test_evidence import CONTRACT, payload, record
from test_specialists import supported_reports

SENTINEL = "sk-or-SENTINEL-0123456789"
MODEL = "deepseek/deepseek-v4.1-flash-1017"
OPEN = "iov_openrouter.transport.open_url"


def completion(content, **overrides):
    body = {"id": "gen-synthetic", "model": MODEL, "provider": "DeepInfra",
            "choices": [{"index": 0, "finish_reason": "stop", "native_finish_reason": "stop",
                         "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 60, "total_tokens": 160, "cost": 0.00003,
                      "prompt_tokens_details": {"cached_tokens": 0}, "completion_tokens_details": {"reasoning_tokens": 0}}}
    body.update(overrides)
    return body


def served(body):
    return io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())


def abstain(role, coverage=1.):
    return {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": 0., "confidence": 0., "coverage": coverage,
            "evidence_cited": [], "abstain": True, "rationale": "Synthetic test report."}


def answer(request, timeout=None):
    """Synthetic OpenRouter endpoint: replies according to the requested schema."""
    sent = json.loads(request.data)
    schema = sent["response_format"]["json_schema"]["schema"]
    if schema["title"] == "Smoke":
        content = {"status": "ok"}
    elif schema["title"] == "SingleReport":
        content = {"diagnosis": "insufficient_evidence", "confidence": .5, "evidence_cited": [], "rationale": "Synthetic."}
    else:
        content = supported_reports()[schema["properties"]["agent"]["const"]]
    return served(completion(json.dumps(content)))


class OpenRouterTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "configs/openrouter_diagnosis.json").read_text())
        self.routing = json.loads((ROOT / "configs/openrouter_routing.json").read_text())
        self.policy = load_policy()
        self.workflow = json.loads((ROOT / "configs/orchestration.json").read_text())
        self.case = parse_case(record(payload()), "medium_train", 1, CONTRACT)
        self.request = build_request(EVIDENCE_TOOLS["congestion"](self.case), "congestion", self.config)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def transport(self, **kwargs):
        return OpenRouterTransport(self.config, self.routing, self.folder / "calls.jsonl", kwargs.pop("key", SENTINEL), **kwargs)

    def test_shipped_configs_validate_and_unsafe_routing_is_rejected(self):
        validate_config(self.config)
        validate_routing(self.routing, self.config)
        self.assertEqual(set(self.config), set(json.loads((ROOT / "configs/diagnosis.json").read_text())))
        changes = [{"unknown": 1}, {"version": 2}, {"provider": "other"}, {"model": "qwen3.5:9b"}, {"api_key_env": "BAD NAME"},
                   {"accepted_returned_models": ["someone/else"]}, {"expected_provider_name": ""},
                   {"reasoning": {"effort": "high", "exclude": True}}, {"structured_output": {"mode": "text", "strict": True}}]
        for key, value in (("allow_fallbacks", True), ("require_parameters", False), ("order", ["a", "b"]), ("order", []),
                           ("data_collection", "maybe"), ("quantizations", [])):
            changes.append({"routing": {**self.routing["routing"], key: value}})
        changes.append({"routing": {**self.routing["routing"], "sort": "price"}})
        for change in changes:
            with self.assertRaises(ValueError, msg=str(change)):
                validate_routing({**self.routing, **change}, self.config)
        for base_url in ("http://openrouter.ai", "https://example.com", "https://openrouter.ai:8443"):
            with self.assertRaises(ValueError):
                validate_routing(self.routing, {**self.config, "base_url": base_url})

    def test_request_translation_is_exact_and_unknown_fields_are_refused(self):
        body = translate_request(self.request, self.routing)
        self.assertEqual(set(body), {"model", "messages", "stream", "temperature", "seed", "max_tokens", "reasoning", "response_format", "provider"})
        self.assertEqual((body["model"], body["stream"], body["temperature"], body["seed"], body["max_tokens"]), (MODEL, False, 0, 42, 1024))
        self.assertEqual(body["messages"], self.request["messages"])
        self.assertEqual(body["reasoning"], {"effort": "none", "exclude": True})
        self.assertEqual(body["provider"], self.routing["routing"])
        self.assertEqual(body["response_format"], {"type": "json_schema", "json_schema": {
            "name": "agent_report", "strict": True, "schema": self.request["format"]}})
        self.assertNotIn("num_ctx", json.dumps(body))
        loose = {**self.routing, "structured_output": {"mode": "json_object", "strict": False}}
        self.assertEqual(translate_request(self.request, loose)["response_format"], {"type": "json_object"})
        for change in ({"think": True}, {"stream": True}, {"model": "other"}, {"tools": []},
                       {"options": {**self.request["options"], "top_p": 1}}, {"format": "json"}):
            with self.assertRaises(ValueError):
                translate_request({**self.request, **change}, self.routing)
        with self.assertRaises(ValueError):
            translate_request({k: v for k, v in self.request.items() if k != "format"}, self.routing)

    def test_success_is_normalized_logged_and_sent_once_to_the_pinned_endpoint(self):
        report = abstain("congestion")
        slug = completion(json.dumps(report), model="deepseek/deepseek-v4.1-flash-20261017")
        with patch(OPEN, return_value=served(slug)) as opened:
            result = run_case(self.case, "congestion", self.config, self.policy, self.transport(), "live")
        self.assertEqual(result["execution_status"], "completed", result.get("error"))
        self.assertEqual((result["prompt_tokens"], result["completion_tokens"]), (100, 60))
        self.assertEqual(result["response"]["returned_model"], MODEL)
        self.assertEqual(opened.call_count, 1)
        sent, timeout = opened.call_args.args
        self.assertEqual((sent.full_url, sent.get_method(), timeout), (CHAT_URL, "POST", 120))
        self.assertEqual(sent.get_header("Authorization"), "Bearer " + SENTINEL)
        self.assertEqual(set(k.lower() for k in sent.headers), {"content-type", "accept", "authorization"})
        entries = read_log(self.folder / "calls.jsonl")
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["request_sha256"], result["request_sha256"])
        self.assertEqual((entry["status"], entry["provider"], entry["returned_model"], entry["cost_usd"]),
                         ("ok", "DeepInfra", "deepseek/deepseek-v4.1-flash-20261017", 0.00003))
        logged = (self.folder / "calls.jsonl").read_text()
        for secret in (SENTINEL, "Synthetic test report", "SESSION_SECRET", "queue_occupancy"):
            self.assertNotIn(secret, logged)
        self.assertNotIn(SENTINEL, json.dumps(result))

    def test_response_failures_map_to_explicit_statuses(self):
        good = json.dumps(abstain("congestion"))
        choice = completion(good)["choices"][0]
        cases = [
            (completion(good, model="someone/else"), "model_mismatch"),
            (completion(good, model=None), "invalid_service_response"),
            (completion(good, provider="Other Host"), "provider_mismatch"),
            (completion(good, provider=None), "provider_mismatch"),
            (completion(None, choices=[{**choice, "finish_reason": "length", "message": {"role": "assistant", "content": None}}]), "output_limit"),
            (completion(good, choices=[{**choice, "finish_reason": "content_filter"}]), "service_error"),
            (completion(good, choices=[{**choice, "finish_reason": "error", "error": {"code": 502, "message": "Provider disconnected"}}]), "service_error"),
            (completion(good, choices=[{**choice, "finish_reason": "tool_calls"}]), "invalid_service_response"),
            (completion(good, choices=[{**choice, "message": {"role": "assistant", "content": good, "tool_calls": [{"id": "x"}]}}]), "invalid_service_response"),
            (completion(good, choices=[choice, choice]), "invalid_service_response"),
            (completion(good, choices=[{**choice, "message": {"role": "assistant", "content": good, "reasoning": "hidden"}}]), "reasoning_not_disabled"),
            (completion(good, usage={"prompt_tokens": 100, "completion_tokens": 60, "completion_tokens_details": {"reasoning_tokens": 7}}), "reasoning_not_disabled"),
            ({"error": {"code": 429, "message": "Rate limit exceeded", "metadata": {"error_type": "rate_limit_exceeded"}}}, "rate_limited"),
            ({"error": {"code": "server_error", "message": "Internal"}}, "service_error"),
            (b"not json", "invalid_service_response"),
            (b'{"id": 1, "id": 2}', "invalid_service_response"),
            (b"[]", "invalid_service_response"),
            (completion("not a report"), "invalid_report"),
        ]
        for index, (body, expected) in enumerate(cases):
            with patch(OPEN, return_value=served(body)) as opened:
                result = run_case(self.case, "congestion", self.config, self.policy, self.transport(), "live")
            self.assertEqual(result["execution_status"], expected, (index, result.get("error")))
            self.assertEqual(opened.call_count, 1)
            self.assertIsNone(result["report"])
        small = {**self.config, "max_response_bytes": 64}
        with patch(OPEN, return_value=served(completion(good))):
            result = run_case(self.case, "congestion", small, self.policy,
                              OpenRouterTransport(small, self.routing, None, SENTINEL), "live")
        self.assertEqual(result["execution_status"], "response_limit")
        unmeasured = completion(good, usage={"prompt_tokens": "many"})
        with patch(OPEN, return_value=served(unmeasured)):
            result = run_case(self.case, "congestion", self.config, self.policy, self.transport(), "live")
        self.assertEqual((result["execution_status"], result["prompt_tokens"], result["completion_tokens"]), ("completed", None, None))
        self.assertEqual(read_log(self.folder / "calls.jsonl")[12]["error_type"], "rate_limit_exceeded")

    def test_http_and_connection_failures_are_classified_without_retry(self):
        def http(code, text="{}"):
            return HTTPError(CHAT_URL, code, "error", {}, io.BytesIO(text.encode()))
        errors = [(http(401, json.dumps({"error": {"code": 401, "message": "Invalid key " + SENTINEL}})), "auth_error"),
                  (http(403), "auth_error"), (http(402), "insufficient_credits"), (http(429), "rate_limited"),
                  (http(404), "model_unavailable"), (http(408), "timeout"), (http(400, "not json"), "service_error"),
                  (http(503), "service_error"), (http(302), "service_error"),
                  (socket.timeout(), "timeout"), (URLError(socket.timeout()), "timeout"),
                  (URLError("offline"), "service_unavailable"), (ConnectionResetError(), "service_unavailable")]
        for error, expected in errors:
            with patch(OPEN, side_effect=error) as opened:
                with self.assertRaises(ModelError) as raised:
                    self.transport()(self.config, self.request)
            self.assertEqual(raised.exception.status, expected)
            self.assertEqual(opened.call_count, 1)
            self.assertNotIn(SENTINEL, str(raised.exception))
        entries = read_log(self.folder / "calls.jsonl")
        self.assertEqual([e["status"] for e in entries], [expected for _, expected in errors])
        self.assertEqual((entries[0]["http_status"], entries[0]["error_message"]), (401, "Invalid key [key]"))
        self.assertNotIn(SENTINEL, (self.folder / "calls.jsonl").read_text())
        with patch(OPEN) as opened:
            with self.assertRaises(ModelError) as raised:
                OpenRouterTransport({**self.config, "max_request_bytes": 10}, self.routing, None, SENTINEL)(
                    {**self.config, "max_request_bytes": 10}, self.request)
            self.assertEqual(raised.exception.status, "input_limit")
            with self.assertRaises(ValueError):
                self.transport()(self.config, {**self.request, "think": True})
            self.assertEqual(opened.call_count, 0)
        self.assertEqual(read_log(self.folder / "calls.jsonl")[-1]["status"], "invalid_request")

    def test_key_comes_from_environment_then_env_file_and_never_leaks(self):
        env = self.folder / ".env"
        env.write_text("# comment\nOTHER=unrelated\nexport OPENROUTER='" + SENTINEL + "'\n")
        self.assertEqual(load_key("OPENROUTER", env, {}), SENTINEL)
        self.assertEqual(load_key("OPENROUTER", env, {"OPENROUTER": "from-environment"}), "from-environment")
        env.write_text("OPENROUTER=plain-value # trailing comment\n")
        self.assertEqual(load_key("OPENROUTER", env, {}), "plain-value")
        self.assertNotIn("OTHER", os.environ)
        for text in ("", "OPENROUTER=\n", "OPENROUTER=has space\n", "OTHER=x\n"):
            env.write_text(text)
            with self.assertRaises(ModelError) as raised:
                load_key("OPENROUTER", env, {})
            self.assertEqual(raised.exception.status, "auth_error")
        with patch(OPEN) as opened, patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER", None)
            result = run_case(self.case, "congestion", self.config, self.policy,
                              self.transport(key=None, env_path=self.folder / "absent.env"), "live")
            self.assertEqual((result["execution_status"], opened.call_count), ("auth_error", 0))
        self.assertFalse(read_log(self.folder / "calls.jsonl")[0]["http_attempted"])
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example/"))

    def test_collaborative_and_single_agent_runs_complete_with_measured_tokens(self):
        with patch(OPEN, side_effect=answer) as opened:
            result = run_workflow(self.case, self.config, self.policy, self.workflow, self.transport(), "live")
        self.assertEqual(result["execution_status"], "completed", result.get("decision"))
        self.assertEqual((result["agent_calls"], result["debate_rounds"]), (8, 1))
        self.assertEqual(opened.call_count, 8)
        self.assertEqual(result["budget"]["known_token_subtotal"], 8 * 160)
        self.assertEqual(result["budget"]["unmeasured_calls"], 0)
        with patch(OPEN, side_effect=answer):
            single = run_single(self.case, self.config, self.policy, self.workflow, self.transport(), "live")
        self.assertEqual((single["execution_status"], single["diagnosis"]), ("completed", "insufficient_evidence"))
        usage = summarize_log(self.folder / "calls.jsonl")
        self.assertEqual((usage["http_attempts"], usage["statuses"], usage["providers"]), (9, {"ok": 9}, ["DeepInfra"]))
        self.assertEqual(usage["prompt_tokens"], {"known_subtotal": 900, "unmeasured_calls": 0})
        self.assertAlmostEqual(usage["cost_usd"]["known_subtotal"], 9 * 0.00003)

    def environment(self, **changes):
        value = {"status": "ready", "provider": "openrouter", "config_sha256": digest(ROOT / "configs/openrouter_diagnosis.json"),
                 "routing_sha256": digest(ROOT / "configs/openrouter_routing.json"),
                 "openrouter": {"status": "inference_verified", "model": {"id": MODEL}, "endpoint": {"tag": "deepinfra/fp8"}}}
        value.update(changes)
        path = self.folder / f"environment_{len(list(self.folder.glob('environment_*')))}.json"
        path.write_text(json.dumps(value))
        return path

    def test_runner_writes_committed_bundles_and_refuses_unsafe_invocations(self):
        archive = self.folder / "data.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Monitoring-Dataset/medium_train_sft.jsonl", json.dumps(record(payload())) + "\n")
        base = ["--archive", str(archive), "--case-id", "CASE_SECRET", "--environment", str(self.environment())]
        expected = {"specialist": {"trace.json", "reports.json"}, "single": {"trace.json", "prediction.json"},
                    "specialists": {"trace.json", "reports.json", *(f"roles/{r}.json" for r in EVIDENCE_TOOLS)},
                    "collaborate": {"trace.json", "prediction.json", "reports.json"}}
        with patch(OPEN, side_effect=answer), patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            for mode, files in expected.items():
                output = self.folder / mode
                self.assertEqual(run.main([mode, *base, "--allow-data-egress", "--output-dir", str(output)]), 0, mode)
                manifest = json.loads((output / "run_manifest.json").read_text())
                self.assertEqual(set(manifest["artifacts_sha256"]), files)
                for name, value in manifest["artifacts_sha256"].items():
                    self.assertEqual(digest(output / name), value)
                self.assertEqual((manifest["task"], manifest["provider"], manifest["origin"], manifest["execution_status"]),
                                 ("T27", "openrouter", "live", "completed"))
                self.assertEqual(manifest["call_log_sha256"], digest(output / "openrouter_calls.jsonl"))
                self.assertEqual(manifest["api_usage"]["http_attempts"], manifest["agent_calls"])
                self.assertIn("iov_openrouter/transport.py", manifest["source_sha256"])
                trace = json.loads((output / "trace.json").read_text())
                self.assertEqual((trace["run_id"], trace["origin"]), (manifest["run_id"], "live"))
                for path in output.rglob("*"):
                    if path.is_file():
                        self.assertNotIn(SENTINEL.encode(), path.read_bytes(), path)
            verifier_off = self.folder / "verifier_off"
            self.assertEqual(run.main(["collaborate", *base, "--verifier-off", "--allow-data-egress", "--output-dir", str(verifier_off)]), 0)
            self.assertEqual(json.loads((verifier_off / "prediction.json").read_text())["method"], "verifier_off")
            self.assertEqual(run.main(["specialist", *base, "--allow-data-egress", "--output-dir", str(self.folder / "specialist")]), 1)
        prediction = json.loads((self.folder / "collaborate/prediction.json").read_text())
        trace = json.loads((self.folder / "collaborate/trace.json").read_text())
        for key in ("run_id", "origin", "execution_status", "case_id", "split", "diagnosis", "decision", "simulated_ledger_event", "agent_calls", "tool_calls"):
            self.assertEqual(prediction[key], trace[key], key)
        refusals = {
            "no_egress": ["specialist", *base],
            "stale_record": ["specialist", *base[:4], "--environment", str(self.environment(routing_sha256="0" * 64)), "--allow-data-egress"],
            "blocked_record": ["specialist", *base[:4], "--environment", str(self.environment(status="blocked")), "--allow-data-egress"],
            "ollama_record": ["specialist", *base[:4], "--environment", str(self.environment(provider="ollama")), "--allow-data-egress"],
            "verifier_flag": ["single", *base, "--verifier-off", "--allow-data-egress"],
        }
        with patch(OPEN) as opened, patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            for name, arguments in refusals.items():
                self.assertEqual(run.main([*arguments, "--output-dir", str(self.folder / name)]), 1, name)
                self.assertFalse((self.folder / name).exists(), name)
            with self.assertRaises(SystemExit):
                run.main(["specialist", *base, "--split", "medium_test", "--allow-data-egress", "--output-dir", str(self.folder / "test_split")])
            self.assertEqual(opened.call_count, 0)

    def listings(self, parameters=None, **endpoint):
        parameters = parameters or ["temperature", "seed", "max_tokens", "reasoning", "response_format", "structured_outputs"]
        model = {"id": MODEL, "canonical_slug": "deepseek/deepseek-v4.1-flash-20261017", "context_length": 1048576,
                 "supported_parameters": parameters, "pricing": {"prompt": "0.00000003", "completion": "0.0000002"},
                 "reasoning": {"mandatory": False, "supported_efforts": ["max", "high", "low", "none"]}}
        pinned = {"tag": "deepinfra/fp8", "provider_name": "DeepInfra", "quantization": "fp8", "supported_parameters": parameters,
                  "pricing": {"prompt": "0.000000098", "completion": "0.000000294"}, **endpoint}

        def serve(request, timeout=None):
            url = request.full_url
            if url.endswith("/chat/completions"):
                return answer(request)
            self.assertIn(request.get_header("Authorization"), (None, "Bearer " + SENTINEL))
            if url.endswith("/key"):
                self.assertEqual(request.get_header("Authorization"), "Bearer " + SENTINEL)
                return served({"data": {"label": "sk-or-...789", "limit_remaining": 4.5, "is_free_tier": False}})
            self.assertIsNone(request.get_header("Authorization"))
            if url.endswith("/endpoints"):
                return served({"data": {"id": MODEL, "endpoints": [{"tag": "deepseek", "provider_name": "DeepSeek"}, pinned]}})
            return served({"data": [{"id": "someone/else"}, model]})
        return serve

    def test_preflight_records_identity_without_key_or_course_data(self):
        with patch(OPEN, side_effect=self.listings()), patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            ready = self.folder / "ready.json"
            self.assertEqual(check.main(["--output", str(ready), "--inference"]), 0)
            self.assertEqual(check.main(["--output", str(ready), "--inference"]), 1)
            listed = self.folder / "listed.json"
            self.assertEqual(check.main(["--output", str(listed)]), 0)
        report = json.loads(ready.read_text())
        inner = report["openrouter"]
        self.assertEqual((report["status"], inner["status"], report["course_data_sent"]), ("ready", "inference_verified", False))
        self.assertEqual((inner["model"]["id"], inner["endpoint"]["tag"], inner["key"]), (MODEL, "deepinfra/fp8", {"limit_remaining": 4.5, "is_free_tier": False}))
        self.assertEqual(inner["usage"]["http_attempts"], 3)
        self.assertTrue(all(report["checks"].values()), report["checks"])
        check.require_ready(report, ROOT / "configs/openrouter_diagnosis.json", ROOT / "configs/openrouter_routing.json", self.config, self.routing)
        for path in (ready, self.folder / "ready.json.calls.jsonl", listed):
            self.assertNotIn(SENTINEL, path.read_text())
            self.assertNotIn("sk-or-", path.read_text())
        partial = json.loads(listed.read_text())
        self.assertEqual((partial["status"], partial["openrouter"]["status"]), ("ready", "model_available"))
        with self.assertRaises(ValueError):
            check.require_ready(partial, ROOT / "configs/openrouter_diagnosis.json", ROOT / "configs/openrouter_routing.json", self.config, self.routing)
        blocked = {"no_structured": self.listings(["temperature", "seed", "max_tokens", "reasoning", "response_format"]),
                   "wrong_provider": self.listings(provider_name="Someone Else"), "wrong_quantization": self.listings(quantization="fp4"),
                   "missing_endpoint": self.listings(tag="deepinfra/fp8/flex")}
        failing = {"no_structured": "endpoint_supports_parameters", "wrong_provider": "provider_name_matches",
                   "wrong_quantization": "quantization_matches", "missing_endpoint": "endpoint_listed"}
        for name, server in blocked.items():
            with patch(OPEN, side_effect=server), patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
                self.assertEqual(check.main(["--output", str(self.folder / f"{name}.json"), "--inference"]), 1, name)
            report = json.loads((self.folder / f"{name}.json").read_text())
            self.assertEqual(report["status"], "blocked")
            self.assertIs(report["checks"][failing[name]], False, name)
            self.assertNotIn("smoke", report["openrouter"], name)
            self.assertFalse((self.folder / f"{name}.json.calls.jsonl").exists(), name)

    def test_batch_reuses_the_unchanged_runner_stops_on_rate_limit_and_merges_shards(self):
        archive = self.folder / "data.zip"
        rows = []
        for case_id, behavior in (("CASE_A", "honest_congestion_full_queue"), ("CASE_B", "malicious_blackhole")):
            row = record(payload())
            row.update(sample_id=case_id, ground_truth={"true_behavior": behavior})
            rows.append(json.dumps(row))
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Monitoring-Dataset/medium_train_sft.jsonl", "\n".join(rows) + "\n")
        environment = self.environment()
        bindings = (base_batch.http_chat, base_batch.protocol_for, base_batch.execute_one)

        def run_shard(name, cases, **kwargs):
            return api_batch.run_api_batch(archive, "medium_train", cases, list(METHODS), 1, self.folder / name,
                                           environment_path=environment, allow_data_egress=True, **kwargs)
        with patch(OPEN, side_effect=answer) as opened, patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            first = run_shard("shard_a", ["CASE_A"])
            self.assertEqual(opened.call_count, 1 + 8 + 8)
        self.assertEqual((first["status"], first["terminal_predictions"], first["failed_predictions"]), ("complete", 5, 0))
        protocol = first["protocol"]
        self.assertEqual((protocol["methods"], protocol["origin"], protocol["provider"]["name"]), (list(METHODS), "live", "openrouter"))
        plain = base_batch.protocol_for(archive, "medium_train", ["CASE_A"], ["threshold"], 1, None, ROOT / "configs/orchestration.json",
                                        ROOT / "configs/decision_policy.json", ROOT / "artifacts/baseline/validation/threshold_config.json", None, None, None)
        self.assertEqual((protocol["source_sha256"], protocol["prompt_sha256"]), (plain["source_sha256"], plain["prompt_sha256"]))
        self.assertEqual({"model", "routing", "environment"} - set(protocol["inputs_sha256"]), set())
        self.assertEqual(bindings, (base_batch.http_chat, base_batch.protocol_for, base_batch.execute_one))
        cases_b = self.folder / "cases_b.json"
        cases_b.write_text(json.dumps(["CASE_B"]))
        command = ["--archive", str(archive), "--cases", str(cases_b), "--environment", str(environment), "--output-dir", str(self.folder / "shard_b")]
        limited = HTTPError("url", 429, "limited", {}, io.BytesIO(b"{}"))
        with patch(OPEN, side_effect=limited) as opened, patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            self.assertEqual(api_batch.main(command), 1)
            self.assertFalse((self.folder / "shard_b").exists())
            self.assertEqual(api_batch.main([*command, "--allow-data-egress"]), 3)
            self.assertEqual(opened.call_count, 1)
        self.assertEqual(bindings, (base_batch.http_chat, base_batch.protocol_for, base_batch.execute_one))
        stopped = read(self.folder / "shard_b/run_manifest.json")
        self.assertEqual((stopped["status"], stopped["terminal_predictions"], stopped["failed_predictions"]), ("incomplete", 3, 1))
        self.assertEqual(len(list((self.folder / "shard_b/cases").iterdir())), 3)
        with self.assertRaises(ValueError):
            api_merge.merge([self.folder / "shard_a", self.folder / "shard_b"], archive, self.folder / "early")
        with patch(OPEN, side_effect=answer), patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            self.assertEqual(api_batch.main([*command, "--allow-data-egress"]), 1)
            self.assertEqual(api_batch.main([*command, "--allow-data-egress", "--resume"]), 0)
            for arguments in (["--split", "medium_test"], ["--split", "easy_test"]):
                with self.assertRaises(SystemExit):
                    api_batch.main([*command, "--allow-data-egress", *arguments])
            with self.assertRaises(ValueError):
                api_batch.run_api_batch(archive, "medium_test", ["CASE_A"], ["single_agent"], 1, self.folder / "test",
                                        environment_path=environment, allow_data_egress=True)
        summary = api_merge.merge([self.folder / "shard_a", self.folder / "shard_b"], archive, self.folder / "merged", ["CASE_A", "CASE_B"])
        by_method = {row["method"]: row for row in summary}
        self.assertEqual(set(by_method), set(METHODS))
        self.assertTrue(all(row["accuracy"]["denominator"] == 2 for row in summary))
        self.assertEqual((by_method["single_agent"]["failure_rate"]["numerator"], by_method["single_agent"]["failure_reasons"]), (1, {"rate_limited": 1}))
        self.assertEqual(by_method["collaborative"]["failure_rate"]["numerator"], 0)
        comparison = api_compare.compare(self.folder / "merged", archive, resamples=20)
        pair = comparison["paired_correctness"]["single_agent vs collaborative"]
        self.assertEqual(sum(pair[k] for k in ("both_correct", "only_first", "only_second", "neither")), 2)
        self.assertEqual(comparison["per_detailed_label"]["single_agent"]["malicious_blackhole"]["outcomes"]["failure"], 1)
        self.assertEqual((api_compare.exact_mcnemar(0, 0), api_compare.exact_mcnemar(5, 0)), (1.0, 0.0625))
        manifest = read(self.folder / "merged/merge_manifest.json")
        self.assertEqual((manifest["cases"], manifest["expected_predictions"], len(manifest["shards"])), (2, 10, 2))
        self.assertEqual(len((self.folder / "merged/predictions.jsonl").read_text().splitlines()), 10)
        for arguments in (([self.folder / "shard_a", self.folder / "shard_a"], None), ([self.folder / "shard_a"], ["CASE_A", "CASE_B"])):
            with self.assertRaises(ValueError):
                api_merge.merge(arguments[0], archive, self.folder / "refused", arguments[1])
        for path in self.folder.rglob("*"):
            if path.is_file():
                self.assertNotIn(SENTINEL.encode(), path.read_bytes(), path)

    def test_reasoning_is_switched_on_only_by_an_explicit_routing_file(self):
        on = {**self.routing, "reasoning": {"effort": "medium", "exclude": True}, "reasoning_token_allowance": 4096}
        validate_routing(on, self.config)
        for bad in ({**self.routing, "reasoning": {"effort": "medium", "exclude": True}}, {**self.routing, "reasoning_token_allowance": 100},
                    {**on, "reasoning": {"effort": "medium", "exclude": False}}, {**on, "reasoning": {"effort": "huge", "exclude": True}},
                    {**on, "reasoning_token_allowance": 0}, {**on, "reasoning_token_allowance": True}, {**on, "reasoning_token_allowance": 40000}):
            with self.assertRaises(ValueError):
                validate_routing(bad, self.config)
        body = translate_request(self.request, on)
        self.assertEqual((body["max_tokens"], body["reasoning"]), (1024 + 4096, {"effort": "medium", "exclude": True}))
        self.assertEqual(translate_request(self.request, self.routing)["max_tokens"], 1024)
        good = json.dumps(abstain("congestion"))
        choice = completion(good)["choices"][0]

        def usage(completion_tokens, reasoning_tokens=None):
            value = {"prompt_tokens": 100, "completion_tokens": completion_tokens, "cost": 0.001}
            if reasoning_tokens is not None:
                value["completion_tokens_details"] = {"reasoning_tokens": reasoning_tokens}
            return value
        hidden = [{**choice, "message": {"role": "assistant", "content": good, "reasoning": "SECRET_THOUGHT", "reasoning_details": [{"text": "SECRET_THOUGHT"}]}}]
        cases = [(completion(good, usage=usage(900, 700)), "completed", 200), (completion(good, usage=usage(3000, 2500), choices=hidden), "completed", 500),
                 (completion(good, usage=usage(3000, 500)), "output_limit", 2500), (completion(good, usage=usage(3000)), "completed", None),
                 (completion(None, usage=usage(5120, 5120), choices=[{**choice, "finish_reason": "length", "message": {"role": "assistant", "content": None}}]), "output_limit", 0)]
        log = self.folder / "reasoning.jsonl"
        for body, status, visible in cases:
            with patch(OPEN, return_value=served(body)):
                result = run_case(self.case, "congestion", self.config, self.policy, OpenRouterTransport(self.config, on, log, SENTINEL), "live")
            self.assertEqual((result["execution_status"], result["completion_tokens"]), (status, visible))
            self.assertNotIn("SECRET_THOUGHT", json.dumps(result))
        entries = read_log(log)
        self.assertEqual([(e["reasoning_tokens"], e["completion_tokens"], e["visible_completion_tokens"], e["reasoning_effort"]) for e in entries[:2]],
                         [(700, 900, 200, "medium"), (2500, 3000, 500, "medium")])
        self.assertNotIn("SECRET_THOUGHT", log.read_text())
        self.assertEqual(summarize_log(log)["reasoning_efforts"], ["medium"])
        routing_file = self.folder / "reasoning_routing.json"
        routing_file.write_text(json.dumps(on))
        listed = self.listings()

        def thinking(request, timeout=None):
            if not request.full_url.endswith("/chat/completions"):
                return listed(request, timeout)
            body = json.loads(answer(request).read())
            body["usage"]["completion_tokens_details"] = {"reasoning_tokens": 40}
            return served(body)
        with patch.dict(os.environ, {"OPENROUTER": SENTINEL}):
            with patch(OPEN, side_effect=listed):
                self.assertEqual(check.main(["--routing", str(routing_file), "--output", str(self.folder / "silent.json"), "--inference"]), 1)
            with patch(OPEN, side_effect=thinking):
                self.assertEqual(check.main(["--routing", str(routing_file), "--output", str(self.folder / "thinking.json"), "--inference"]), 0)
        self.assertIs(json.loads((self.folder / "silent.json").read_text())["checks"]["reasoning_tokens_observed"], False)
        report = json.loads((self.folder / "thinking.json").read_text())
        self.assertEqual((report["status"], report["checks"]["reasoning_tokens_observed"]), ("ready", True))
        self.assertNotIn("no_reasoning_tokens", report["checks"])
        self.assertEqual(report["openrouter"]["requested_reasoning"], {"effort": "medium", "listed_efforts": ["max", "high", "low", "none"],
                                                                      "effort_is_listed": False, "token_allowance": 4096})

    def test_synthetic_preflight_window_is_not_course_data(self):
        case = check.synthetic_case()
        self.assertEqual((case.case_id, case.split, case.status), ("SYNTHETIC_PREFLIGHT", "synthetic_preflight", "ready"))


if __name__ == "__main__":
    unittest.main()
