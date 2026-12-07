"""Four-specialist scope, citation, abstention and failure accounting regressions."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from iov_diagnosis.data import ROOT, EvidenceCase, parse_case
from iov_diagnosis.decision import load_policy
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS
from iov_diagnosis.ollama import ModelError
from iov_diagnosis.specialists import ROLES, mock_transport, run_specialists, validate_workflow
from test_evidence import CONTRACT, payload, record


def supported_reports():
    facts = {
        "link": ("raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean", -57.5, "opposes", .1),
        "congestion": ("raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean", 97., "supports", .85),
        "mobility": ("raw_sources.watchdog_direct_observation.observed_route_change_count", 2, "opposes", .1),
        "witness": ("raw_sources.watchdog_direct_observation.observed_shortfall_fraction", .7, "supports", .85),
    }
    return {role: {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": score, "confidence": .9,
                   "coverage": 1., "abstain": False, "rationale": "Controlled synthetic causal evidence.",
                   "evidence_cited": [{"field": field, "value": value, "supports": CAUSE_BY_ROLE[role], "stance": stance}]}
            for role, (field, value, stance, score) in facts.items()}


class SpecialistTests(unittest.TestCase):
    def setUp(self):
        self.model = json.loads((ROOT / "configs/diagnosis.json").read_text())
        self.workflow = json.loads((ROOT / "configs/specialists.json").read_text())
        self.policy = load_policy()
        self.case = parse_case(record(payload()), "relay_train", 1, CONTRACT)

    def run_reports(self, reports, **kwargs):
        return run_specialists(self.case, self.model, self.policy, self.workflow,
                               mock_transport(reports), "mock", **kwargs)

    def test_all_four_supported_reports_have_distinct_scopes_and_shared_loss(self):
        requests = []
        base = mock_transport(supported_reports())
        def transport(config, request):
            requests.append(deepcopy(request))
            return base(config, request)
        result = run_specialists(self.case, self.model, self.policy, self.workflow, transport, "mock")
        self.assertEqual(result["execution_status"], "completed")
        self.assertEqual((result["agent_calls"], result["tool_calls"]), (4, 4))
        self.assertEqual(list(result["reports"]), list(ROLES))
        self.assertEqual(result["correction_requested"], [])
        self.assertIsNone(result["final_relay_verdict"])
        self.assertEqual(len({r["messages"][0]["content"] for r in requests}), 4)
        views = []
        for role, request in zip(ROLES, requests):
            user = json.loads(request["messages"][1]["content"])
            self.assertEqual(user["view"], EVIDENCE_TOOLS[role](self.case))
            self.assertEqual(set(user), {"tool", "view", "citation_values", "rule_checks"})
            self.assertNotIn("SECRET", request["messages"][1]["content"])
            self.assertEqual(request["format"]["properties"]["cause"]["const"], CAUSE_BY_ROLE[role])
            self.assertTrue(result["verified_reports"][role]["assessed"])
            self.assertEqual(result["verified_reports"][role]["verification"], 1.)
            views.append(user["view"])
        self.assertTrue(all(v["loss_summary"] == views[0]["loss_summary"] for v in views))
        self.assertIsNone(result["prompt_tokens"])
        self.assertEqual(result["prompt_tokens_unmeasured_calls"], 4)

    def test_missing_all_causal_evidence_accepts_only_neutral_abstention(self):
        telemetry = payload(); telemetry["raw_sources"] = {}
        case = parse_case(record(telemetry), "relay_train", 1, CONTRACT)
        reports = {role: {"agent": role, "cause": cause, "score": 0., "confidence": 0., "coverage": 0.,
                          "evidence_cited": [], "abstain": True, "rationale": "No causal observations."}
                   for role, cause in CAUSE_BY_ROLE.items()}
        result = run_specialists(case, self.model, self.policy, self.workflow, mock_transport(reports), "mock")
        self.assertEqual(result["execution_status"], "completed")
        self.assertTrue(all(r["abstain"] and not r["assessed"] for r in result["verified_reports"].values()))
        reports["link"]["abstain"] = False
        result = run_specialists(case, self.model, self.policy, self.workflow, mock_transport(reports), "mock")
        self.assertEqual(result["role_failures"], {"link": "invalid_report"})

    def test_bad_role_coverage_and_multi_cause_are_explicit_partial_failures(self):
        for altered in (supported_reports()["link"], {**supported_reports()["congestion"], "coverage": .5},
                        {**supported_reports()["congestion"], "scores": {"link": .5}}):
            reports = supported_reports(); reports["congestion"] = altered
            result = self.run_reports(reports)
            self.assertEqual(result["execution_status"], "partial_failure")
            self.assertEqual(result["role_failures"], {"congestion": "invalid_report"})
            self.assertEqual(len(result["reports"]), 3)
            self.assertEqual(result["agent_calls"], 4)
            self.assertIsNone(result["final_relay_verdict"])

    def test_cross_role_citation_is_rejected_without_correction_call(self):
        reports = supported_reports()
        reports["link"]["evidence_cited"] = [{"field": reports["congestion"]["evidence_cited"][0]["field"],
                                               "value": 97., "supports": "link", "stance": "opposes"}]
        result = self.run_reports(reports)
        self.assertEqual(result["execution_status"], "completed")
        self.assertEqual(result["verified_reports"]["link"]["passed_citations"], [])
        self.assertEqual(result["correction_requested"], ["link"])
        self.assertEqual(result["agent_calls"], 4)

    def test_service_failure_preserves_other_roles_and_checkpoints(self):
        requests, snapshots = [], []
        base = mock_transport(supported_reports())
        def transport(config, request):
            role = request["format"]["properties"]["agent"]["const"]
            requests.append(role)
            if role == "mobility":
                raise ModelError("timeout", "Synthetic timeout")
            return base(config, request)
        result = run_specialists(self.case, self.model, self.policy, self.workflow, transport, "mock",
                                 lambda trace: snapshots.append(deepcopy(trace)))
        self.assertEqual(requests, list(ROLES))
        self.assertEqual(result["role_failures"], {"mobility": "timeout"})
        self.assertEqual(snapshots[-1]["execution_status"], "partial_failure")
        self.assertEqual([s["agent_calls"] for s in snapshots], sorted(s["agent_calls"] for s in snapshots))
        self.assertEqual(max(s["agent_calls"] for s in snapshots), 4)
        self.assertTrue(any(s["roles"].get("link", {}).get("report") for s in snapshots))

    def test_unknown_usage_is_not_summed_as_zero(self):
        base = mock_transport(supported_reports())
        def transport(config, request):
            r = base(config, request)
            if request["format"]["properties"]["agent"]["const"] != "link":
                r.update(prompt_eval_count=100, eval_count=20)
            return r
        result = run_specialists(self.case, self.model, self.policy, self.workflow, transport, "mock")
        self.assertIsNone(result["prompt_tokens"])
        self.assertEqual(result["prompt_tokens_known_subtotal"], 300)
        self.assertEqual(result["completion_tokens_unmeasured_calls"], 1)

    def test_invalid_case_never_calls_a_model(self):
        result = run_specialists(EvidenceCase("bad", "relay_train", 1, "invalid_input"),
                                 self.model, self.policy, self.workflow,
                                 lambda c,p: self.fail("Invalid case must not call model"), "mock")
        self.assertEqual(result["execution_status"], "invalid_input")
        self.assertEqual(result["agent_calls"], 0)

    def test_workflow_and_mock_fixture_require_exactly_four_roles(self):
        for config in ({**self.workflow, "role_order": ["link"] * 4}, {**self.workflow, "max_model_calls": 5},
                       {**self.workflow, "retries": True}, {**self.workflow, "rounds": 2}):
            with self.assertRaises(ValueError):
                validate_workflow(config)
        with self.assertRaises(ValueError):
            mock_transport({"link": supported_reports()["link"]})

    def test_cli_success_partial_failure_and_failure_replay_rejection(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            archive = folder / "data.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("Monitoring-Dataset/relay_train_sft.jsonl", json.dumps(record(payload())) + "\n")
            fixture = folder / "mock.json"
            fixture.write_text(json.dumps({"origin": "synthetic", "reports": supported_reports()}))
            command = [sys.executable, "-m", "iov_diagnosis.specialists", "--archive", str(archive),
                       "--case-id", "CASE_SECRET", "--mock-reports", str(fixture), "--output-dir", str(folder / "success")]
            success = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(success.returncode, 0, success.stderr)
            self.assertEqual(len(list((folder / "success/roles").glob("*.json"))), 4)
            trace = json.loads((folder / "success/trace.json").read_text())
            self.assertEqual(trace["origin"], "mock")
            self.assertEqual(trace["agent_calls"], 4)
            self.assertEqual(subprocess.run(command, cwd=ROOT, capture_output=True).returncode, 1)
            bad = supported_reports(); bad["mobility"]["coverage"] = .5
            fixture.write_text(json.dumps({"origin": "synthetic", "reports": bad}))
            command[-1] = str(folder / "failure")
            failed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(failed.returncode, 1)
            trace = json.loads((folder / "failure/trace.json").read_text())
            self.assertEqual(trace["role_failures"], {"mobility": "invalid_report"})
            replay = subprocess.run([sys.executable, "-m", "iov_diagnosis.review", "--archive", str(archive),
                                     "--case-id", "CASE_SECRET", "--reports", str(folder / "failure/reports.json"),
                                     "--output", str(folder / "replay.json")], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(replay.returncode, 1)
            self.assertIn("failed specialist execution", replay.stderr)


if __name__ == "__main__":
    unittest.main()
