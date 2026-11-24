"""T28: benign outcome for windows in which no monitor observes a forwarding shortfall."""

from copy import deepcopy
import json
import unittest

from iov_diagnosis.collaborate import scripted_transport
from iov_diagnosis.data import ROOT, parse_case
from iov_diagnosis.decision import arbitrate, load_policy, witness_gate
from iov_diagnosis.specialists import ROLES
from iov_diagnosis.workflow import run_workflow
from test_evidence import CONTRACT, payload, record
from test_specialists import supported_reports


def window(local=(100, 97), neighbours=((100, 96), (100, 99))):
    """Synthetic window; each pair is (packets received, packets forwarded) for one monitor."""
    value = payload()
    sources = value["raw_sources"]
    sources["watchdog_direct_observation"].update(packets_overheard_received=local[0], packets_overheard_forwarded=local[1])
    reports = sources["other_watchdog_query"]["watchdog_reports"]
    for report, (received, forwarded) in zip(reports, neighbours):
        report.update(packets_overheard_received=received, packets_overheard_forwarded=forwarded, report_age_s=5)
    del reports[len(neighbours):]
    return parse_case(record(value), "medium_train", 1, CONTRACT)


def verified(malicious=.1, benign=.1):
    return {role: {"assessed": True, "abstain": False, "confidence": 1., "verification": 1., "coverage": 1.,
                   "score": malicious if role == "witness" else benign} for role in ROLES}


class NoShortfallTests(unittest.TestCase):
    def setUp(self):
        self.policy = load_policy()
        self.old = {**self.policy, "no_shortfall_below": None}

    def decide(self, case, policy=None, **scores):
        policy = policy or self.policy
        return arbitrate(verified(**scores), witness_gate(case, policy), policy)

    def test_shipped_policy_enables_the_declared_limit_and_older_policies_do_not(self):
        self.assertEqual((self.policy["version"], self.policy["no_shortfall_below"]), (3, .2))
        declared = json.loads((ROOT / "artifacts/openrouter/T28_declaration.json").read_text())
        self.assertEqual(declared["parameter"]["value"], self.policy["no_shortfall_below"])
        path = ROOT / "configs/decision_policy.json"
        legacy = json.loads(path.read_text())
        del legacy["no_shortfall_below"]
        with self.subTest("missing key keeps the rule off"):
            import tempfile
            from pathlib import Path
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / "policy.json"
                target.write_text(json.dumps(legacy))
                self.assertIsNone(load_policy(target)["no_shortfall_below"])
                for bad in (-.1, 1.5, "0.2", True, float("nan")):
                    target.write_text(json.dumps({**legacy, "no_shortfall_below": bad}))
                    with self.assertRaises(ValueError):
                        load_policy(target)

    def test_no_observed_loss_is_benign_without_debate_only_under_the_new_policy(self):
        case = window()
        new, old = self.decide(case), self.decide(case, self.old)
        self.assertEqual((new["diagnosis"], new["justification"]), ("benign", "No monitor observed a forwarding shortfall"))
        self.assertEqual((new["debate_requested"], new["dominant_benign_causes"]), (False, []))
        self.assertTrue(new["no_shortfall"]["applied"])
        self.assertAlmostEqual(new["no_shortfall"]["max_observed_shortfall"], .04)
        self.assertEqual(old["diagnosis"], "insufficient_evidence")
        self.assertFalse(old["no_shortfall"]["applied"])
        self.assertEqual({k: v for k, v in new.items() if k not in ("diagnosis", "justification", "no_shortfall", "debate_requested")},
                         {k: v for k, v in old.items() if k not in ("diagnosis", "justification", "no_shortfall", "debate_requested")})

    def test_any_monitor_at_or_above_the_limit_keeps_the_original_rules(self):
        for case in (window(local=(100, 80)), window(neighbours=((100, 96), (100, 79))), window(local=(100, 30), neighbours=((100, 30), (100, 30)))):
            for scores in ({}, {"malicious": .9}, {"benign": .9}):
                new, old = self.decide(case, **scores), self.decide(case, self.old, **scores)
                self.assertFalse(new["no_shortfall"]["applied"])
                self.assertEqual((new["diagnosis"], new["justification"], new["debate_requested"]),
                                 (old["diagnosis"], old["justification"], old["debate_requested"]))
        accused = self.decide(window(local=(100, 30), neighbours=((100, 30), (100, 30))), malicious=.9)
        self.assertEqual(accused["diagnosis"], "malicious")

    def test_exact_limit_missing_counts_and_missing_gate_details_do_not_trigger(self):
        self.assertFalse(self.decide(window(local=(100, 80), neighbours=((100, 99), (100, 99))))["no_shortfall"]["applied"])
        self.assertTrue(self.decide(window(local=(1000, 801), neighbours=((100, 99), (100, 99))))["no_shortfall"]["applied"])
        value = payload()
        value["raw_sources"]["watchdog_direct_observation"].pop("packets_overheard_forwarded")
        value["raw_sources"]["other_watchdog_query"]["watchdog_reports"] = []
        unknown = parse_case(record(value), "medium_train", 1, CONTRACT)
        result = self.decide(unknown)
        self.assertEqual((result["no_shortfall"]["applied"], result["no_shortfall"]["max_observed_shortfall"]), (False, None))
        self.assertEqual(arbitrate(verified(), {"passed": False}, self.policy)["diagnosis"], "insufficient_evidence")

    def test_workflow_returns_benign_with_four_calls_and_no_debate(self):
        model = json.loads((ROOT / "configs/diagnosis.json").read_text())
        config = json.loads((ROOT / "configs/orchestration.json").read_text())
        script = {"origin": "synthetic", "first": {role: {"report": report} for role, report in supported_reports().items()}}
        for role in ROLES:
            script["first"][role]["report"].update(evidence_cited=[], score=.1, confidence=.9)
        case = window()
        result = run_workflow(case, model, self.policy, config, scripted_transport(deepcopy(script), model), "mock", verifier_enabled=False)
        self.assertEqual((result["execution_status"], result["diagnosis"], result["debate_rounds"], result["agent_calls"]), ("completed", "benign", 0, 4))
        self.assertEqual(result["simulated_ledger_event"]["reputation_loss"], "0")
        before = run_workflow(case, model, self.old, config, scripted_transport(deepcopy(script), model), "mock", verifier_enabled=False)
        self.assertEqual(before["diagnosis"], "insufficient_evidence")


if __name__ == "__main__":
    unittest.main()
