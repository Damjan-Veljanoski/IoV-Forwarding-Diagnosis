import _test_env  # noqa: F401  (must precede iov_diagnosis imports)
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
import unittest.mock

from iov_diagnosis.data import ROOT
from iov_diagnosis.decision import (AgentReport, DIRECTION_RULES, arbitrate, citation_rules, diagnose_reports, domain_rules, load_policy,
                                    repair_guidance, rule_condition, supports_cause, verify_report, witness_gate)
from iov_diagnosis.evidence import EVIDENCE_TOOLS
from iov_diagnosis.data import parse_case
from iov_diagnosis.ledger import MockLedger, wrongful_loss
from test_evidence import CONTRACT, payload, record


def report(case, role, field, value, score=0.9, stance="supports"):
    view = EVIDENCE_TOOLS[role](case)
    return {"agent": role, "cause": view["cause"], "score": score, "confidence": 0.9,
            "coverage": view["coverage"]["fraction"], "abstain": False, "rationale": "Synthetic test report",
            "evidence_cited": [{"field": field, "value": value, "supports": view["cause"], "stance": stance}]}


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.policy = load_policy()
        self.case = parse_case(record(payload()), "relay_train", 1, CONTRACT)
        self.queue = "raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean"

    def test_schema_rejects_multi_cause_and_wrong_role(self):
        raw = report(self.case, "congestion", self.queue, 97.0)
        raw["scores"] = {"link": 0.1}
        with self.assertRaises(ValueError): AgentReport.model_validate(raw)
        raw.pop("scores");raw["cause"] = "malicious"
        with self.assertRaises(ValueError): AgentReport.model_validate(raw)

    def test_citation_rules_text_matches_verifier_thresholds(self):
        # One concrete reference per rule; supports_cause must flip exactly at the stated threshold.
        samples = {"link": ["raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean"],
                   "congestion": [self.queue, "raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent",
                                  "raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms"],
                   "mobility": ["raw_sources.watchdog_direct_observation.observed_route_change_count",
                                "raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps#mean",
                                "raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg#observed_total_heading_change_deg"],
                   "witness": ["raw_sources.watchdog_direct_observation.observed_shortfall_fraction"]}
        for role, rules in DIRECTION_RULES.items():
            text = citation_rules(role, self.policy)
            self.assertIn("loss_summary", text)
            for (description, op, key, unit), reference in zip(rules, samples[role], strict=True):
                threshold = self.policy[key]
                self.assertIn(f"{op} {threshold:g}{unit}", text)
                at, past = (threshold, threshold + 1) if op == ">=" else (threshold, threshold - 1)
                below = threshold - 0.5 if op == ">=" else threshold + 0.5
                self.assertTrue(supports_cause(reference, at, role, self.policy))
                self.assertTrue(supports_cause(reference, past, role, self.policy))
                self.assertFalse(supports_cause(reference, below, role, self.policy))
            self.assertIsNone(supports_cause("loss_summary.observed_shortfall_fraction", 0.9, role, self.policy))

    def test_repair_guidance_explains_each_failed_citation(self):
        raw = report(self.case, "congestion", self.queue, 97.0)
        loss = EVIDENCE_TOOLS["congestion"](self.case)["loss_summary"]["observed_shortfall_fraction"]
        raw["evidence_cited"] += [
            {"field": loss["reference"], "value": loss["value"], "supports": "congestion", "stance": "supports"},
            {"field": self.queue, "value": 97.0, "supports": "congestion", "stance": "opposes"},
            {"field": "unknown", "value": 1, "supports": "congestion", "stance": "supports"}]
        checked = verify_report(self.case, "congestion", raw, self.policy)
        guidance = repair_guidance(self.case, "congestion", raw, checked, self.policy)
        reasons = {(note["field"], note["reason"]) for note in guidance["failed_citations"]}
        self.assertEqual(len(guidance["failed_citations"]), 3)
        self.assertIn((loss["reference"], "this reference has no causal direction rule for your role and can never verify"), reasons)
        self.assertIn((self.queue, "under the citation rules this value favours congestion, so it verifies only with stance supports"), reasons)
        self.assertIn(("unknown", "reference is not in your citation_values"), reasons)
        self.assertIn("verified supports citation", guidance["requirement"])
        self.assertEqual(guidance["rules"], citation_rules("congestion", self.policy))

    def test_single_agent_domain_rules_match_specialist_thresholds(self):
        text = domain_rules(self.policy)
        for role, rules in DIRECTION_RULES.items():
            for rule in rules:
                statement = rule_condition(role, rule, self.policy)
                self.assertIn(statement, text)
                self.assertIn(statement, citation_rules(role, self.policy))
        for mechanic in ("verif", "stance", "cite it"):
            self.assertNotIn(mechanic, text)

    def test_verifier_existence_value_direction_coverage(self):
        raw = report(self.case, "congestion", self.queue, 97.0)
        self.assertTrue(verify_report(self.case, "congestion", raw, self.policy)["assessed"])
        for field, value in [(self.queue, 0.97), ("unknown", 97.0), ("window.duration_s", 10)]:
            bad = deepcopy(raw);bad["evidence_cited"][0].update(field=field, value=value)
            self.assertFalse(verify_report(self.case, "congestion", bad, self.policy)["assessed"])
        bad = deepcopy(raw);bad["coverage"] = 0.5
        self.assertTrue(verify_report(self.case, "congestion", bad, self.policy)["requery"])
        bad = deepcopy(raw);bad["score"] = 0.1
        self.assertFalse(verify_report(self.case, "congestion", bad, self.policy)["assessed"])

    def test_cross_role_and_shared_symptom_cannot_establish_cause(self):
        raw = report(self.case, "link", self.queue, 97.0)
        self.assertFalse(verify_report(self.case, "link", raw, self.policy)["checks"][0]["exists_in_own_view"])
        raw = report(self.case, "link", "loss_summary.observed_shortfall_fraction", 0.7)
        self.assertFalse(verify_report(self.case, "link", raw, self.policy)["assessed"])

    def test_gate_rejects_stale_duplicate_and_contradictory_reports(self):
        data = payload()
        # Default fixture ages exceed its window.
        self.assertFalse(witness_gate(self.case, self.policy)["passed"])
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        for item in reports: item["report_age_s"] = 1
        fresh = parse_case(record(data), "relay_train", 1, CONTRACT)
        self.assertTrue(witness_gate(fresh, self.policy)["passed"])
        reports[1]["watchdog_id"] = reports[0]["watchdog_id"]
        self.assertFalse(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])
        reports[1]["watchdog_id"] = "other"
        third = deepcopy(reports[1]);third.update(watchdog_id="third", packets_overheard_forwarded=10)
        reports.append(third)
        self.assertFalse(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])

    def test_gate_neutral_band_between_contradiction_and_confirmation(self):
        data = payload()
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        for item in reports: item["report_age_s"] = 1
        third = deepcopy(reports[1]);third.update(watchdog_id="third", packets_overheard_forwarded=10)
        reports.append(third)
        case = parse_case(record(data), "relay_train", 1, CONTRACT)
        base = witness_gate(case, self.policy)
        self.assertFalse(base["passed"])
        self.assertTrue(base["contradictory_reliable_reports"])
        # A monitor at or above gate_contradiction_shortfall but below gate_witness_shortfall is neutral.
        bar = max(c["shortfall"] for c in base["monitor_checks"] if c["reference"] in base["contradictory_reliable_reports"])
        neutral = {**self.policy, "gate_contradiction_shortfall": bar}
        result = witness_gate(case, neutral)
        self.assertEqual(result["contradictory_reliable_reports"], [])
        self.assertEqual(len(result["qualifying_monitors"]), len(base["qualifying_monitors"]))
        self.assertTrue(result["passed"])
        # Two confirming monitors are still required at the confirmation threshold.
        self.assertFalse(witness_gate(case, {**neutral, "gate_witness_shortfall": 1.0})["passed"])

    def test_single_monitor_path_needs_heavy_observation_and_no_benign_claim(self):
        # Fixture: neighbor reports are stale; the local watchdog sees shortfall 0.7; queue-drop claim 40; heading change 2.
        self.assertFalse(witness_gate(self.case, self.policy)["passed"])
        self.assertNotIn("single_monitor_path", witness_gate(self.case, self.policy))
        single = {**self.policy, "gate_single_monitor_shortfall": 0.65, "gate_single_monitor_max_queue_drop_claim": 40,
                  "gate_single_monitor_max_heading_change": 75}
        result = witness_gate(self.case, single)
        self.assertTrue(result["passed"])
        self.assertEqual(result["single_monitor_path"]["strong_monitors"], ["local_watchdog"])
        self.assertEqual(len(result["qualifying_monitors"]), 1)  # one qualifying monitor: the two-monitor standard fails
        self.assertFalse(witness_gate(self.case, {**single, "gate_single_monitor_max_queue_drop_claim": 30})["passed"])
        self.assertFalse(witness_gate(self.case, {**single, "gate_single_monitor_max_heading_change": 1})["passed"])
        self.assertFalse(witness_gate(self.case, {**single, "gate_single_monitor_shortfall": 0.75})["passed"])
        self.assertFalse(witness_gate(self.case, {**single, "monitor_min_rssi_dbm": -10})["passed"])
        data = payload()
        del data["raw_sources"]["node_or_neighbor_query"]["monitored_node_report"]["queue_drop_percent"]
        missing_claim = parse_case(record(data), "relay_train", 1, CONTRACT)
        self.assertFalse(witness_gate(missing_claim, single)["passed"])
        # A reliable contradiction blocks the two-monitor standard but not this path; duplicates never count.
        data = payload()
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        for item in reports: item["report_age_s"] = 1
        reports[1]["watchdog_id"] = reports[0]["watchdog_id"]
        duplicate = parse_case(record(data), "relay_train", 1, CONTRACT)
        local_off = {**single, "allow_local_monitor": False}
        self.assertFalse(witness_gate(duplicate, local_off)["passed"])

    def test_single_monitor_settings_are_all_or_none_and_at_least_witness_shortfall(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.json"
            base = json.loads(Path(ROOT / "tests/fixtures/decision_policy_test.json").read_text(encoding="utf-8"))
            for bad in ({"gate_single_monitor_shortfall": 0.65},
                        {"gate_single_monitor_shortfall": base["witness_shortfall"] - 0.01,
                         "gate_single_monitor_max_queue_drop_claim": 40, "gate_single_monitor_max_heading_change": 75}):
                path.write_text(json.dumps({**base, **bad}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_policy(path)
            path.write_text(json.dumps({**base, "gate_single_monitor_shortfall": None}), encoding="utf-8")
            self.assertIsNone(load_policy(path).get("gate_single_monitor_shortfall"))

    def test_gate_contradiction_threshold_cannot_exceed_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "policy.json"
            path.write_text(json.dumps({**self.policy, "gate_witness_shortfall": 0.4, "gate_contradiction_shortfall": 0.5}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must not exceed"):
                load_policy(path)

    def test_paper_full_precision_example(self):
        values = [("link", .8, 1., 1., .1), ("congestion", .75, 1., .9, .85),
                  ("mobility", .7, 1., .67, .15), ("witness", .4, .75, .5, .4)]
        verified = {role: {"assessed": True, "abstain": False, "confidence": c, "verification": v,
                           "coverage": k, "score": s} for role,c,v,k,s in values}
        # The proposal's worked example is illustrative; a benign threshold of 0.5 reproduces its stated outcome.
        result = arbitrate(verified, {"passed": False}, {**self.policy, "theta_benign": .5})
        self.assertEqual(result["diagnosis"], "benign")
        self.assertAlmostEqual(result["cause_support"]["congestion"], .57375)
        self.assertAlmostEqual(result["K"], .73625)
        self.assertFalse(result["debate_requested"])

    def test_local_and_one_neighbor_can_corroborate(self):
        data = payload()
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        reports[:] = reports[:1]
        reports[0]["report_age_s"] = 1
        case = parse_case(record(data), "relay_train", 1, CONTRACT)
        result = witness_gate(case, self.policy)
        self.assertTrue(result["passed"])
        self.assertEqual({item["source"] for item in result["qualifying_monitors"]},
                         {"local_watchdog", "neighbor_watchdog"})
        neighbors_only = {**self.policy, "allow_local_monitor": False}
        self.assertFalse(witness_gate(case, neighbors_only)["passed"])

    def test_local_alone_and_stale_single_neighbor_do_not_corroborate(self):
        data = payload()
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        reports[:] = reports[:1]  # Its age is 12s against a 10s window.
        self.assertFalse(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])
        reports.clear()
        self.assertFalse(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])

    def test_unusable_local_counts_do_not_supply_second_monitor(self):
        for received, forwarded in ((0, 0), (2, 3), (None, 3)):
            data = payload()
            data["raw_sources"]["watchdog_direct_observation"].update(
                packets_overheard_received=received, packets_overheard_forwarded=forwarded)
            reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
            reports[:] = reports[:1]
            reports[0]["report_age_s"] = 1
            self.assertFalse(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])

    def test_rule_checks_match_the_verifier_and_list_missing_evidence(self):
        from iov_diagnosis.decision import rule_checks, verify_report
        for role in EVIDENCE_TOOLS:
            view = EVIDENCE_TOOLS[role](self.case)
            checks = rule_checks(view, role, self.policy)
            self.assertFalse(any(c["reference"].startswith("loss_summary") for c in checks))
            for check in (c for c in checks if c["available"] and c.get("verifiable", True)):
                stance = "supports" if check["holds"] else "opposes"
                report = {"agent": role, "cause": "malicious" if role == "witness" else role, "score": .8 if check["holds"] else .2,
                          "confidence": .5, "coverage": view["coverage"]["fraction"], "abstain": False, "rationale": "unit",
                          "evidence_cited": [{"field": check["reference"], "value": check["value"],
                                              "supports": "malicious" if role == "witness" else role, "stance": stance}]}
                self.assertTrue(verify_report(self.case, role, report, self.policy)["checks"][0]["passed"], check)
        telemetry = payload()
        del telemetry["raw_sources"]["node_or_neighbor_query"]["monitored_node_report"]["queue_drop_percent"]
        telemetry["raw_sources"]["other_watchdog_query"]["watchdog_reports"] = []
        case = parse_case(record(telemetry), "relay_train", 1, CONTRACT)
        congestion = rule_checks(EVIDENCE_TOOLS["congestion"](case), "congestion", self.policy)
        missing = [c for c in congestion if not c["available"]]
        self.assertEqual([c["reference"] for c in missing], ["raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent"])
        self.assertIn("not evidence for or against", missing[0]["statement"])
        witness = rule_checks(EVIDENCE_TOOLS["witness"](case), "witness", self.policy)
        self.assertTrue(any(not c["available"] and "watchdog_reports" in c["reference"] for c in witness))
        self.assertEqual({c["observer"] for c in witness if c["available"]}, {"local_watchdog"})

    def test_unset_policy_settings_are_refused(self):
        for key in ("allow_local_monitor", "weak_rssi_dbm", "monitor_min_rssi_dbm", "negligible_loss_fraction", "theta_high",
                    "gate_witness_shortfall", "gate_contradiction_shortfall"):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "policy.json"
                path.write_text(json.dumps({**self.policy, key: None}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "not set"):
                    load_policy(path)
        # The development candidate (T24) sets every value; it must load and keep the proposal's debate margin.
        shipped = load_policy(ROOT / "configs/decision_policy.json")
        self.assertEqual(shipped["debate_margin"], 0.15)

    def test_weak_or_missing_local_visibility_does_not_supply_second_monitor(self):
        for samples in ([], [{"t_s": 10, "value": -90.0}], None):
            data = payload()
            reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
            reports[:] = reports[:1]
            reports[0]["report_age_s"] = 1
            local = data["raw_sources"]["watchdog_direct_observation"]
            local["watchdog_measured_rssi_from_node_dbm_samples"] = samples
            result = witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)
            self.assertFalse(result["passed"])

    def test_reliable_local_forwarding_is_contradictory(self):
        data = payload()
        data["raw_sources"]["watchdog_direct_observation"]["packets_overheard_forwarded"] = 10
        for report in data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]:
            report["report_age_s"] = 1
        result = witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)
        self.assertFalse(result["passed"])
        self.assertIn("raw_sources.watchdog_direct_observation", result["contradictory_reliable_reports"])

    def test_two_neighbors_still_work_without_qualified_local(self):
        data = payload()
        data["raw_sources"]["watchdog_direct_observation"]["watchdog_measured_rssi_from_node_dbm_samples"] = []
        for report in data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]:
            report["report_age_s"] = 1
        self.assertTrue(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])

    def test_spread_at_boundary_is_inclusive(self):
        data = payload()
        data["raw_sources"]["watchdog_direct_observation"]["packets_overheard_forwarded"] = 2
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        reports[:] = reports[:1]
        reports[0].update(report_age_s=1, packets_overheard_forwarded=4)
        self.assertTrue(witness_gate(parse_case(record(data), "relay_train", 1, CONTRACT), self.policy)["passed"])

    def test_accusation_requires_all_benign_assessed(self):
        verified = {role: {"assessed": True, "abstain": False, "confidence": 1., "verification": 1.,
                           "coverage": 1., "score": .9 if role=="witness" else .1}
                    for role in EVIDENCE_TOOLS}
        self.assertEqual(arbitrate(verified, {"passed": True}, self.policy)["diagnosis"], "malicious")
        for role in ("link", "congestion", "mobility"):
            partial = deepcopy(verified);partial.pop(role)
            self.assertEqual(arbitrate(partial, {"passed": True}, self.policy)["diagnosis"], "insufficient_evidence")
        verified["link"]["coverage"] = .49
        self.assertEqual(arbitrate(verified, {"passed": True}, self.policy)["diagnosis"], "insufficient_evidence")

    def test_request_schema_limits_citations_to_direction_checked_fields(self):
        from iov_diagnosis.decision import citation_index, eligible_citations
        from iov_diagnosis.diagnose import build_request
        model = {"model": "m", "options": {"temperature": 0}}
        for role in ("link", "congestion", "mobility", "witness"):
            view = EVIDENCE_TOOLS[role](self.case)
            request = build_request(view, role, model, self.policy)
            citation = request["format"]["$defs"]["Citation"]["properties"]
            eligible = eligible_citations(view, role, self.policy)
            self.assertTrue(eligible, role)
            self.assertEqual(citation["field"]["enum"], eligible)
            self.assertEqual(citation["supports"]["const"], view["cause"])
            self.assertFalse(any(f.startswith("loss_summary") for f in eligible))
            values = citation_index(view)
            for field in eligible:  # every allowed field has a verifier direction rule
                self.assertIsNotNone(supports_cause(field, values[field], role, self.policy))
            self.assertIn(json.dumps(citation["field"]), request["messages"][0]["content"])
        witness = eligible_citations(EVIDENCE_TOOLS["witness"](self.case), "witness", self.policy)
        self.assertTrue(all(f.startswith("raw_sources.") and f.endswith(".observed_shortfall_fraction") for f in witness))
        empty = EVIDENCE_TOOLS["mobility"](self.case)
        empty = {**empty, "observations": []}
        with unittest.mock.patch("iov_diagnosis.diagnose.eligible_citations", return_value=[]):
            request = build_request(empty, "mobility", model, self.policy)
        self.assertEqual(request["format"]["properties"]["evidence_cited"]["maxItems"], 0)
        self.assertEqual(request["format"]["$defs"]["Citation"]["properties"]["field"], {"title": "Field", "type": "string"})

    def test_K_excludes_confidence_and_debate_is_strict(self):
        verified = {role: {"assessed": True, "abstain": False, "confidence": 0., "verification": 1.,
                           "coverage": 1., "score": .5} for role in EVIDENCE_TOOLS}
        self.assertEqual(arbitrate(verified, {"passed": False}, self.policy)["K"], 1)
        for role in verified: verified[role].update(confidence=1., score=.5)
        verified["witness"]["score"] = .65
        self.assertFalse(arbitrate(verified, {"passed": False}, self.policy)["debate_requested"])
        verified["witness"]["score"] = .64
        self.assertTrue(arbitrate(verified, {"passed": False}, self.policy)["debate_requested"])

    def test_empty_reports_abstain(self):
        result=diagnose_reports(self.case, {}, self.policy)
        self.assertEqual(result["decision"]["diagnosis"], "insufficient_evidence")
        data = payload()
        local = data["raw_sources"]["watchdog_direct_observation"]
        local.update(avg_forwarding_delay_ms=20, observed_route_change_count=0)
        relay = data["raw_sources"]["node_or_neighbor_query"]["monitored_node_report"]
        relay["queue_drop_percent"] = 0
        for item in relay["queue_occupancy_percent_samples"]: item["value"] = 20.0
        for item in data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]: item["report_age_s"] = 1
        case = parse_case(record(data), "relay_train", 1, CONTRACT)
        reports = {
            "link": report(case, "link", "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean", -57.5, .1, "opposes"),
            "congestion": report(case, "congestion", self.queue, 20., .1, "opposes"),
            "mobility": report(case, "mobility", "raw_sources.watchdog_direct_observation.observed_route_change_count", 0, .1, "opposes"),
            "witness": report(case, "witness", "raw_sources.watchdog_direct_observation.observed_shortfall_fraction", .7),
        }
        self.assertEqual(diagnose_reports(case, reports, self.policy)["decision"]["diagnosis"], "malicious")
        relay["queue_occupancy_percent_samples"][0]["value"] = 100.
        relay["queue_occupancy_percent_samples"][1]["value"] = 100.
        case = parse_case(record(data), "relay_train", 1, CONTRACT)
        reports["congestion"] = report(case, "congestion", self.queue, 100.)
        self.assertEqual(diagnose_reports(case, reports, self.policy)["decision"]["diagnosis"], "benign")


class LedgerTests(unittest.TestCase):
    def test_retries_concurrency_and_conflicting_retry(self):
        ledger=MockLedger()
        with ThreadPoolExecutor(max_workers=4) as pool:
            events=list(pool.map(lambda _:ledger.apply("one", "relay", "malicious", 2),range(8)))
        self.assertEqual(len(ledger.events),1)
        self.assertEqual(str(ledger.accounts["relay"]["reputation"]),"0.9")
        self.assertEqual(events[0],ledger.apply("one", "relay", "malicious", 2.0))
        with self.assertRaises(ValueError):ledger.apply("one", "relay", "benign", 2)

    def test_abstention_no_penalty_and_wrongful_loss(self):
        ledger=MockLedger()
        bad=ledger.apply("bad", "relay", "malicious", 3)
        uncertain=ledger.apply("u", "relay", "insufficient_evidence", 2)
        self.assertTrue(uncertain["rediagnose"])
        self.assertEqual(uncertain["reputation_loss"],"0")
        loss=wrongful_loss([bad,uncertain],{"bad":"benign","u":"malicious"})
        self.assertEqual(loss,{"reputation_lost":"0.1","payment_withheld":"3"})
        failure=ledger.apply("f", "relay", None, 1, "timeout")
        self.assertEqual(failure["payment_withheld"],"0")


if __name__ == "__main__": unittest.main()
