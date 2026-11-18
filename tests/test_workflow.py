"""T09 graph branches, single debate, rollback, budgets and failure accounting."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time
import unittest
import zipfile

from iov_diagnosis.collaborate import scripted_transport
from iov_diagnosis.data import ROOT, EvidenceCase, parse_case
from iov_diagnosis.decision import arbitrate, load_policy
from iov_diagnosis.workflow import run_workflow, validate_workflow
from iov_diagnosis.specialists import ROLES
from test_evidence import CONTRACT, payload, record
from test_specialists import supported_reports


def read_plan():
    return json.loads((ROOT / "configs/experiment_plan_relay.json").read_text(encoding="utf-8"))


def script_for(reports=None):
    return {"origin": "synthetic", "first": {role: {"report": report} for role, report in (reports or supported_reports()).items()}}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.model = json.loads((ROOT / "configs/diagnosis.json").read_text())
        self.config = json.loads((ROOT / "configs/orchestration.json").read_text())
        self.policy = load_policy()
        self.case = parse_case(record(payload()), "relay_train", 1, CONTRACT)

    def run_script(self, script=None, config=None, **kwargs):
        return run_workflow(self.case, self.model, self.policy, config or self.config,
                            scripted_transport(script or script_for(), self.model), "mock", **kwargs)

    def test_exact_debate_margin_near_boundary_and_benign_tie(self):
        verified = {r: {"assessed": True, "abstain": False, "confidence": 1., "verification": 1., "coverage": 1., "score": 0.} for r in ROLES}
        for score, expected in ((.15, False), (.15-1e-13, True), (.15+1e-13, False)):
            verified["witness"]["score"] = score
            self.assertEqual(arbitrate(verified, {"passed": False}, self.policy)["debate_requested"], expected)
        verified["link"]["score"] = verified["congestion"]["score"] = .8
        self.assertFalse(arbitrate(verified, {"passed": False}, self.policy)["debate_requested"])

    def test_no_debate_conditional_path(self):
        reports = supported_reports(); reports["witness"]["score"] = .6
        result = self.run_script(script_for(reports))
        self.assertEqual(result["execution_status"], "completed")
        self.assertEqual(result["diagnosis"], "benign")
        self.assertEqual(result["agent_calls"], 4)
        self.assertEqual(result["debate_rounds"], 0)
        self.assertEqual(len(result["arbitrations"]), 1)
        self.assertNotIn("correct", [e.get("node") for e in result["events"]])

    def test_one_debate_and_only_arbiter_decides(self):
        result = self.run_script()
        self.assertEqual((result["agent_calls"], result["debate_rounds"]), (8, 1))
        self.assertEqual(len(result["arbitrations"]), 2)
        self.assertFalse(result["decision"]["debate_requested"])
        self.assertTrue(result["decision"]["debate_condition_after_review"])
        self.assertEqual(result["diagnosis"], "benign")
        self.assertEqual(result["simulated_ledger_event"]["reputation_loss"], "0")

    def test_malicious_verdict_still_requires_all_benign_causes_and_witness_gate(self):
        telemetry = payload()
        relay = telemetry["raw_sources"]["node_or_neighbor_query"]["monitored_node_report"]
        for sample in relay["queue_occupancy_percent_samples"]:
            sample["value"] = 6.
        relay["queue_drop_percent"] = 0.
        for monitor in telemetry["raw_sources"]["other_watchdog_query"]["watchdog_reports"]:
            monitor["report_age_s"] = 1
        case = parse_case(record(telemetry), "relay_train", 1, CONTRACT)
        reports = supported_reports()
        reports["congestion"].update(score=.1, evidence_cited=[{
            "field": "raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean",
            "value": 6., "supports": "congestion", "stance": "opposes"}])
        result = run_workflow(case, self.model, self.policy, self.config,
                              scripted_transport(script_for(reports), self.model), "mock")
        self.assertEqual(result["diagnosis"], "malicious")
        self.assertTrue(result["decision"]["benign_causes_assessed"])
        self.assertTrue(result["decision"]["witness_gate"]["passed"])
        self.assertEqual(result["simulated_ledger_event"]["reputation_loss"], "0.2")
        reports["mobility"]["abstain"] = True
        blocked = run_workflow(case, self.model, self.policy, self.config,
                               scripted_transport(script_for(reports), self.model), "mock")
        self.assertNotEqual(blocked["diagnosis"], "malicious")
        self.assertEqual(blocked["simulated_ledger_event"]["reputation_loss"], "0")

    def test_one_correction_repairs_invalid_own_citations(self):
        script = script_for()
        script["first"]["link"]["report"]["evidence_cited"][0]["field"] = "not_in_own_view"
        script["correction"] = {"link": {"report": supported_reports()["link"]}}
        script["debate"] = {"link": {"report": supported_reports()["link"]}}
        result = self.run_script(script)
        self.assertEqual(len(result["corrections"]), 1)
        self.assertTrue(result["corrections"][0]["accepted"])
        self.assertEqual(result["agent_calls"], 9)
        self.assertTrue(result["verified_reports"]["link"]["assessed"])
        correction = next(a for a in result["attempts"] if a["phase"] == "correction")
        context = json.loads(correction["trace"]["request"]["messages"][1]["content"])["orchestration_context"]
        self.assertNotIn("peers", context)
        self.assertEqual(context["repair_guidance"]["failed_citations"],
                         [{"field": "not_in_own_view", "reason": "reference is not in your citation_values"}])
        self.assertIn("Citation rules for link", context["repair_guidance"]["rules"])
        self.assertIn("repair_guidance", correction["trace"]["request"]["messages"][0]["content"])

    def test_bad_json_truncation_and_coverage_have_one_repair(self):
        for item in ({"response": {"done": True, "message": {"role": "assistant", "content": "bad JSON"}}},
                     {"response": {"done": False, "message": {"role": "assistant", "content": "{}"}}},
                     {"report": {**supported_reports()["link"], "coverage": .5}}):
            script = script_for(); script["first"]["link"] = item
            script["correction"] = {"link": {"report": supported_reports()["link"]}}
            result = self.run_script(script)
            self.assertEqual(len(result["corrections"]), 1)
            self.assertEqual(result["execution_status"], "completed")

    def test_unrepaired_structural_failure_never_becomes_a_verdict(self):
        script = script_for(); script["first"]["mobility"]["report"]["agent"] = "link"
        result = self.run_script(script)
        self.assertEqual(result["execution_status"], "failed")
        self.assertIsNone(result["diagnosis"])
        self.assertEqual(result["agent_calls"], 5)
        self.assertEqual(result["simulated_ledger_event"]["payment_withheld"], "0")

    def test_peer_snapshot_is_frozen_and_contains_only_scores_and_passed_cites(self):
        script = script_for()
        script["first"]["link"]["report"]["evidence_cited"].append({"field": "invalid_peer_cite", "value": 7., "supports": "link", "stance": "opposes"})
        revised = supported_reports()["congestion"]; revised["score"] = .95
        script["debate"] = {"congestion": {"report": revised}}
        result = self.run_script(script)
        self.assertEqual(result["reports"]["congestion"]["score"], .95)
        attempt = next(a for a in result["attempts"] if a["phase"] == "debate" and a["role"] == "witness")
        data = json.loads(attempt["trace"]["request"]["messages"][1]["content"])
        peers = data["orchestration_context"]["peers"]
        self.assertTrue(all(set(p) == {"cause", "score", "passed_citations"} for p in peers))
        self.assertEqual(next(p for p in peers if p["cause"] == "congestion")["score"], .85)
        self.assertNotIn("invalid_peer_cite", json.dumps(peers))
        self.assertEqual(data["view"]["role"], "witness")
        for a in result["attempts"]:
            trace = a["trace"]
            self.assertEqual(hashlib.sha256(json.dumps(trace["request"], allow_nan=False).encode()).hexdigest(), trace["request_sha256"])

    def test_changed_score_without_own_view_citation_rolls_back(self):
        for field in ("raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent", "loss_summary.observed_shortfall_fraction"):
            script = script_for(); report = supported_reports()["link"]
            report.update(score=.2, evidence_cited=[{"field": field, "value": 40., "supports": "link", "stance": "opposes"}])
            script["debate"] = {"link": {"report": report}}
            result = self.run_script(script)
            self.assertEqual(result["reports"]["link"]["score"], .1)
            revision = next(r for r in result["revisions"] if r["role"] == "link")
            self.assertFalse(revision["accepted"])
            self.assertEqual(revision["reason"], "changed_score_without_verified_own_view_citation")

    def test_invalid_optional_revision_preserves_valid_pre_debate_report(self):
        script = script_for(); script["debate"] = {role: {"error": "timeout"} for role in ROLES}
        result = self.run_script(script)
        self.assertEqual(result["execution_status"], "completed")
        self.assertTrue(all(not r["accepted"] for r in result["revisions"]))
        self.assertEqual(result["reports"], supported_reports())

    def test_maximum_one_correction_per_role_and_one_debate(self):
        script = script_for()
        for role in ROLES:
            script["first"][role]["report"]["coverage"] = .5
        script["correction"] = script_for()["first"]
        result = self.run_script(script)
        self.assertEqual((len(result["corrections"]), result["debate_rounds"], result["agent_calls"]), (4, 1, 12))
        self.assertEqual(result["budget"]["reserved_tokens"], self.config["max_total_tokens"])
        self.assertEqual(result["execution_status"], "completed")

    def test_call_turn_and_token_limits_fail_closed(self):
        reserve = self.model["options"]["num_ctx"] + self.model["options"]["num_predict"]
        for overrides, status, count in (({"max_calls": 4}, "call_limit", 4), ({"max_turns": 3}, "turn_limit", 3),
                                        ({"max_total_tokens": reserve}, "token_limit", 1)):
            result = self.run_script(config={**self.config, **overrides})
            self.assertEqual(result["execution_status"], status)
            self.assertEqual(result["agent_calls"], count)
            self.assertIsNone(result["diagnosis"])
            self.assertEqual(result["simulated_ledger_event"]["reputation_loss"], "0")

    def test_deadline_after_response_stops_next_call(self):
        now = [0.]
        base = scripted_transport(script_for(), self.model)
        def transport(config, request):
            now[0] = 301.
            return base(config, request)
        result = run_workflow(self.case, self.model, self.policy, self.config, transport, "mock", clock=lambda: now[0])
        self.assertEqual(result["execution_status"], "case_timeout")
        self.assertEqual(result["agent_calls"], 1)
        self.assertIsNone(result["diagnosis"])

    def test_blocking_transport_is_locally_bounded_and_late_response_is_ignored(self):
        release, finished = Event(), Event()
        base = scripted_transport(script_for(), self.model)
        def transport(config, request):
            release.wait(2)
            answer = base(config, request)
            finished.set()
            return answer
        started = time.monotonic()
        try:
            result = run_workflow(self.case, self.model, self.policy, {**self.config, "max_seconds": .1}, transport, "mock")
            self.assertLess(time.monotonic() - started, 1.)
            self.assertEqual(result["execution_status"], "case_timeout")
            self.assertTrue(result["budget"]["local_wait_expired"])
            before = deepcopy(result)
        finally:
            release.set()
        self.assertTrue(finished.wait(1))
        self.assertEqual(result, before)

    def test_reported_token_overrun_is_not_accepted(self):
        base = scripted_transport(script_for(), self.model)
        def transport(config, request):
            response = base(config, request)
            response.update(prompt_eval_count=self.model["options"]["num_ctx"] + 1, eval_count=20)
            return response
        result = run_workflow(self.case, self.model, self.policy, self.config, transport, "mock")
        self.assertEqual(result["execution_status"], "token_limit")
        self.assertIsNone(result["diagnosis"])

    def test_unknown_usage_keeps_unknown_cost_and_service_loss_is_failure(self):
        normal = self.run_script()
        self.assertEqual(normal["budget"]["unmeasured_calls"], 8)
        self.assertEqual(normal["budget"]["known_token_subtotal"], 0)
        script = script_for(); script["first"] = {role: {"error": "service_unavailable"} for role in ROLES}
        failed = self.run_script(script)
        self.assertEqual(failed["execution_status"], "failed")
        self.assertEqual(failed["agent_calls"], 8)
        self.assertIsNone(failed["diagnosis"])

    def test_invalid_input_and_configuration(self):
        result = run_workflow(EvidenceCase("bad", "relay_train", 1, "invalid_input"), self.model, self.policy,
                              self.config, lambda c,p: self.fail("No model on invalid input"), "mock")
        self.assertEqual(result["execution_status"], "invalid_input")
        self.assertEqual(result["agent_calls"], 0)
        for overrides in ({"max_turns": True}, {"max_calls": 13}, {"max_debate_rounds": 2}, {"debate_margin": .2}):
            with self.assertRaises(ValueError):
                validate_workflow({**self.config, **overrides}, self.policy)

    def test_cli_normal_failure_and_preserved_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp); archive = folder / "data.zip"; fixture = folder / "script.json"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Monitoring-Dataset/relay_train_sft.jsonl", json.dumps(record(payload())) + "\n")
            fixture.write_text(json.dumps(script_for()))
            command = [sys.executable, "-m", "iov_diagnosis.collaborate", "--archive", str(archive), "--case-id", "CASE_SECRET",
                       "--mock-script", str(fixture), "--output-dir", str(folder / "success")]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            trace = json.loads((folder / "success/trace.json").read_text())
            self.assertEqual(trace["diagnosis"], "benign")
            self.assertEqual(trace["debate_rounds"], 1)
            self.assertEqual(subprocess.run(command, cwd=ROOT, capture_output=True).returncode, 1)
            script = script_for(); script["first"] = {role: {"error": "service_unavailable"} for role in ROLES}
            fixture.write_text(json.dumps(script)); command[-1] = str(folder / "failure")
            self.assertEqual(subprocess.run(command, cwd=ROOT, capture_output=True).returncode, 1)
            prediction = json.loads((folder / "failure/prediction.json").read_text())
            self.assertIsNone(prediction["diagnosis"])
            self.assertEqual(prediction["execution_status"], "failed")

    def test_triage_closes_negligible_loss_without_calls(self):
        telemetry = payload()
        telemetry["raw_sources"]["watchdog_direct_observation"]["packets_overheard_forwarded"] = 10
        case = parse_case(record(telemetry), "relay_train", 1, CONTRACT)
        policy = {**self.policy, "negligible_loss_fraction": 0.1}

        def no_calls(config, request):
            raise AssertionError("triaged windows must not call the model")
        result = run_workflow(case, self.model, policy, self.config, no_calls, "mock")
        self.assertEqual((result["execution_status"], result["diagnosis"], result["agent_calls"]), ("completed", "benign", 0))
        self.assertTrue(result["decision"]["triaged"])
        self.assertEqual(result["triage"]["observed_shortfall_fraction"], 0.0)
        self.assertEqual(result["simulated_ledger_event"]["reputation_loss"], "0")

    def test_triage_threshold_boundary_and_unavailable_loss_run_fully(self):
        # 10 received, 3 forwarded: shortfall 0.7. At the boundary the window is triaged; just below it is not.
        closed = run_workflow(self.case, self.model, {**self.policy, "negligible_loss_fraction": 0.7}, self.config,
                              scripted_transport(script_for(), self.model), "mock")
        self.assertTrue(closed["triage"]["closed"])
        full = self.run_script()
        self.assertFalse(full["triage"]["closed"])
        self.assertGreaterEqual(full["agent_calls"], 4)
        telemetry = payload()
        del telemetry["raw_sources"]["watchdog_direct_observation"]["packets_overheard_forwarded"]
        case = parse_case(record(telemetry), "relay_train", 1, CONTRACT)
        result = run_workflow(case, self.model, {**self.policy, "negligible_loss_fraction": 1.0}, self.config,
                              scripted_transport(script_for(), self.model), "mock")
        self.assertFalse(result["triage"]["closed"])
        self.assertEqual(result["triage"]["shortfall_status"], "unavailable")

    def test_replay_tuned_settings_never_change_requests_corrections_or_debate(self):
        """Validation selection replays arbitration only; the declared tuned keys must not reach any model input."""
        from iov_diagnosis.decision import citation_rules, domain_rules, repair_guidance, verify_report
        from iov_diagnosis.diagnose import build_request
        from iov_diagnosis.evidence import EVIDENCE_TOOLS
        tuned = read_plan()["validation"]["policy_selection"]
        low = {**self.policy, **{k: min(v) for k, v in tuned["grid"].items()}}
        high = {**self.policy, **{k: max(v) for k, v in tuned["grid"].items()}}
        # Gate-only thresholds are replay-tunable whether or not the current grid lists them.
        low.update(gate_witness_shortfall=0.3, gate_contradiction_shortfall=0.0)
        high.update(gate_witness_shortfall=1.0, gate_contradiction_shortfall=1.0, gate_single_monitor_shortfall=0.6,
                    gate_single_monitor_max_queue_drop_claim=100, gate_single_monitor_max_heading_change=360)
        self.assertEqual(domain_rules(low), domain_rules(high))
        reports = supported_reports()
        reports["link"]["evidence_cited"][0]["stance"] = "opposes"  # forces a failed citation and correction guidance
        for role in ROLES:
            view = EVIDENCE_TOOLS[role](self.case)
            self.assertEqual(citation_rules(role, low), citation_rules(role, high))
            self.assertEqual(build_request(view, role, self.model, low), build_request(view, role, self.model, high))
            checked = [verify_report(self.case, role, reports[role], p) for p in (low, high)]
            self.assertEqual(checked[0], checked[1])
            self.assertEqual(repair_guidance(self.case, role, reports[role], checked[0], low),
                             repair_guidance(self.case, role, reports[role], checked[1], high))
        sent = {}
        for name, policy in (("low", low), ("high", high)):
            requests = []
            transport = scripted_transport(script_for(), self.model)

            def recording(config, request, transport=transport, requests=requests):
                requests.append(json.dumps(request, sort_keys=True))
                return transport(config, request)
            result = run_workflow(self.case, self.model, policy, self.config, recording, "mock")
            sent[name] = (requests, result["debate_rounds"], [c["role"] for c in result["corrections"]])
        self.assertEqual(sent["low"], sent["high"])
        self.assertGreater(len(sent["low"][0]), 4)  # the debate round ran under both policies


if __name__ == "__main__":
    unittest.main()
