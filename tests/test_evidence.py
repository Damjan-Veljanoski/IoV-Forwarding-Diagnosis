"""Input-boundary and missing-evidence regressions using synthetic windows."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from iov_diagnosis.data import ROOT, iter_cases, parse_case
from iov_diagnosis.evidence import EVIDENCE_TOOLS, inspect_role


CONTRACT = json.loads((ROOT / "configs/evidence_contract.json").read_text(encoding="utf-8"))
LOCAL = "raw_sources.watchdog_direct_observation."


def payload():
    samples = [{"t_s": 10, "value": -55.0}, {"t_s": 20, "value": -60.0}]
    return {
        "session_id": "SESSION_SECRET", "monitored_node": "RELAY_SECRET",
        "window": {"start_s": 10, "end_s": 20, "duration_s": 10},
        "raw_sources": {
            "watchdog_direct_observation": {
                "packets_overheard_received": 10, "packets_overheard_forwarded": 3,
                "avg_forwarding_delay_ms": 12.5, "observed_route_change_count": 2,
                "watchdog_measured_rssi_from_node_dbm_samples": deepcopy(samples),
            },
            "node_or_neighbor_query": {
                "monitored_node_report": {"queue_occupancy_percent_samples": [
                    {"t_s": 10, "value": 95.0}, {"t_s": 20, "value": 99.0}
                ], "queue_drop_percent": 40.0},
                "reported_link_quality_window": {
                    "upstream_to_monitored_rssi_dbm_samples": deepcopy(samples),
                    "monitored_to_downstream_rssi_dbm_samples": deepcopy(samples),
                },
            },
            "protocol_message": {"advertised_mobility_window": {
                "speed_samples_mps": [{"t_s": 10, "value": 10.0}, {"t_s": 20, "value": 12.0}],
                "heading_samples_deg": [{"t_s": 10, "value": 359.0}, {"t_s": 20, "value": 1.0}],
            }},
            "other_watchdog_query": {
                "upstream_sent_counter": 12, "downstream_received_counter": 3,
                "watchdog_reports": [
                    {"watchdog_id": identity, "packets_overheard_received": 10,
                     "packets_overheard_forwarded": 3, "avg_rssi_from_monitored_node_dbm": -58.0,
                     "report_age_s": 12}
                    for identity in ("W_SECRET_1", "W_SECRET_2")
                ],
            },
        },
    }


def record(telemetry):
    return {
        "sample_id": "CASE_SECRET", "ground_truth": {"answer": "TRUTH_SECRET"},
        "metadata": {"generation_case": "SCENARIO_SECRET"},
        "messages": [{"role": "user", "content": json.dumps(telemetry)},
                     {"role": "assistant", "content": "ANSWER_SECRET"}],
    }


def views(row):
    case = parse_case(row, "relay_train", 1, CONTRACT)
    return {role: tool(case) for role, tool in EVIDENCE_TOOLS.items()}


class EvidenceTests(unittest.TestCase):
    def test_hidden_answers_identifiers_and_unknown_fields_do_not_pass_through(self):
        data = payload()
        baseline = views(record(data))
        data["session_id"], data["monitored_node"] = "new_session", "new_relay"
        data["task_instruction"] = "INJECTED_SECRET"
        data["raw_sources"]["blockchain_read"] = {"historical_reputation_score": "INJECTED_SECRET"}
        samples = data["raw_sources"]["watchdog_direct_observation"]["watchdog_measured_rssi_from_node_dbm_samples"]
        samples[0]["true_class"] = "INJECTED_SECRET"
        for index, report in enumerate(data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]):
            report["watchdog_id"] = f"renamed_{index}"
            report["true_visibility_probability"] = "INJECTED_SECRET"
        row = record(data)
        row.update(sample_id="changed_case_id", ground_truth={"anything": "INJECTED_SECRET"}, metadata=None)
        row["messages"].append({"role": "system", "content": "INJECTED_SECRET"})
        row["messages"][1]["content"] = {"unexpected": "INJECTED_SECRET"}
        self.assertEqual(baseline, views(row))
        self.assertNotIn("SECRET", json.dumps(baseline))

    def test_role_scopes_and_return_values_are_isolated(self):
        case = parse_case(record(payload()), "relay_train", 1, CONTRACT)
        congestion = EVIDENCE_TOOLS["congestion"](case)
        self.assertFalse(any("rssi" in item["reference"] for item in congestion["observations"]))
        congestion["observations"][1]["value"] = "mutated"
        self.assertNotIn("mutated", json.dumps(EVIDENCE_TOOLS["congestion"](case)))
        with self.assertRaises(ValueError):
            inspect_role(case, "all")

    def test_shared_loss_context_and_one_cause_per_role(self):
        result = views(record(payload()))
        expected = {"link": "link", "congestion": "congestion", "mobility": "mobility", "witness": "malicious"}
        for role, report in result.items():
            self.assertEqual(report["cause"], expected[role])
            self.assertEqual(report["loss_summary"], result["witness"]["loss_summary"])
            self.assertEqual(report["loss_summary"]["observed_shortfall_fraction"]["value"], 0.7)
            self.assertEqual(report["loss_summary"]["loss_timing"]["status"], "unavailable")
            self.assertEqual(report["loss_summary"]["affected_packets_or_types"]["status"], "unavailable")
            self.assertEqual(report["coverage"]["fraction"], 1.0)

    def test_common_loss_alone_does_not_supply_causal_coverage(self):
        data = payload()
        local = data["raw_sources"]["watchdog_direct_observation"]
        data["raw_sources"] = {"watchdog_direct_observation": {
            "packets_overheard_received": local["packets_overheard_received"],
            "packets_overheard_forwarded": local["packets_overheard_forwarded"],
        }}
        result = views(record(data))
        for role in ("link", "congestion", "mobility"):
            self.assertEqual(result[role]["status"], "unavailable")
            self.assertEqual(result[role]["coverage"]["fraction"], 0)
            self.assertEqual(result[role]["loss_summary"]["observed_shortfall_fraction"]["value"], 0.7)
        contract = deepcopy(CONTRACT)
        for rule in contract["fields"]:
            if rule["path"] != "window.duration_s":
                rule["roles"] = [role for role in rule["roles"] if role != "link"]
        case = parse_case(record(payload()), "relay_train", 1, contract)
        self.assertEqual(inspect_role(case, "link")["coverage"]["fraction"], 0)
        self.assertEqual(inspect_role(case, "link")["status"], "unavailable")

    def test_shared_loss_keeps_undefined_counts_unavailable(self):
        data = payload()
        data["raw_sources"]["watchdog_direct_observation"].update(
            packets_overheard_received=0, packets_overheard_forwarded=0)
        for report in views(record(data)).values():
            loss = report["loss_summary"]["observed_shortfall_fraction"]
            self.assertEqual(loss["status"], "undefined_zero_received")
            self.assertIsNone(loss["value"])

    def test_missing_null_zero_and_empty_are_distinct(self):
        for value, expected in ((None, "null"), (0, "available"), ("missing", "missing")):
            data = payload()
            local = data["raw_sources"]["watchdog_direct_observation"]
            if value == "missing":
                del local["avg_forwarding_delay_ms"]
            else:
                local["avg_forwarding_delay_ms"] = value
            report = views(record(data))["congestion"]
            item = next(item for item in report["observations"] if item["reference"].endswith("avg_forwarding_delay_ms"))
            self.assertEqual(item["status"], expected)
        data = payload()
        data["raw_sources"]["other_watchdog_query"]["watchdog_reports"] = []
        witness = views(record(data))["witness"]
        self.assertEqual(witness["neighbor_reports"]["report_count"], 0)
        self.assertTrue(any(item["status"] == "empty" for item in witness["observations"]))

    def test_zero_and_inconsistent_counts_have_undefined_ratios(self):
        for received, forwarded, expected in ((0, 0, "undefined_zero_received"), (2, 3, "inconsistent_counts")):
            data = payload()
            local = data["raw_sources"]["watchdog_direct_observation"]
            local.update(packets_overheard_received=received, packets_overheard_forwarded=forwarded)
            ratio = views(record(data))["witness"]["local_observed_forwarding_ratio"]
            self.assertEqual(ratio["status"], expected)
            self.assertIsNone(ratio["value"])

    def test_duplicate_and_unidentified_monitors_cannot_inflate_distinct_count(self):
        data = payload()
        reports = data["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
        reports[1]["watchdog_id"] = reports[0]["watchdog_id"]
        report = views(record(data))["witness"]
        self.assertEqual(report["neighbor_reports"]["distinct_identified_monitors"], 1)
        self.assertEqual(report["neighbor_reports"]["duplicate_identified_reports"], 1)
        self.assertTrue(all(item["older_than_window"] for item in report["report_age_checks"]))
        del reports[1]["watchdog_id"]
        report = views(record(data))["witness"]
        self.assertEqual(report["neighbor_reports"]["unidentified_reports"], 1)

    def test_times_are_relative_and_headings_wrap_correctly(self):
        data = payload()
        baseline = views(record(data))
        def shift(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key in ("t_s", "start_s", "end_s"):
                        value[key] += 1000
                    else:
                        shift(item)
            elif isinstance(value, list):
                for item in value:
                    shift(item)
        shift(data)
        self.assertEqual(baseline, views(record(data)))
        heading = next(item for item in baseline["mobility"]["observations"] if "heading_samples" in item["reference"])
        self.assertEqual(heading["summary"]["observed_total_heading_change_deg"], 2.0)
        self.assertEqual([sample["t_s"] for sample in heading["value"]], [0, 10])

    def test_invalid_numeric_and_sample_timestamps_are_marked(self):
        data = payload()
        data["raw_sources"]["watchdog_direct_observation"]["avg_forwarding_delay_ms"] = float("inf")
        data["raw_sources"]["protocol_message"]["advertised_mobility_window"]["speed_samples_mps"][0]["t_s"] = 500
        result = views(record(data))
        json.dumps(result, allow_nan=False)
        self.assertTrue(any(item["status"] == "invalid" for item in result["congestion"]["observations"]))
        self.assertTrue(any(item["status"] == "invalid" for item in result["mobility"]["observations"]))

    def test_partial_series_preserves_null_values(self):
        data = payload()
        data["raw_sources"]["watchdog_direct_observation"]["watchdog_measured_rssi_from_node_dbm_samples"][0]["value"] = None
        result = views(record(data))["link"]
        sample = next(item for item in result["observations"] if "watchdog_measured" in item["reference"])
        self.assertEqual(sample["status"], "partial")
        self.assertEqual(sample["summary"]["valid_count"], 1)
        self.assertIsNone(sample["value"][0]["value"])
        self.assertEqual(result["coverage"]["present"], result["coverage"]["expected"])
        self.assertEqual(result["coverage"]["fraction"], 1.0)

    def test_missing_sources_and_malformed_windows_are_explicit(self):
        data = payload()
        del data["raw_sources"]
        self.assertTrue(all(report["status"] == "unavailable" for report in views(record(data)).values()))
        data["window"]["duration_s"] = 99
        self.assertTrue(all(report["status"] == "invalid_input" for report in views(record(data)).values()))

    def test_stream_keeps_malformed_and_duplicate_rows(self):
        row = record(payload())
        with tempfile.TemporaryDirectory() as folder:
            archive_path = Path(folder) / "synthetic.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("Monitoring-Dataset/relay_train_sft.jsonl",
                                 json.dumps(row) + "\n{malformed\n" + json.dumps(row) + "\n")
            cases = list(iter_cases(archive_path, "relay_train"))
        self.assertEqual(len(cases), 3)
        self.assertEqual([case.line_number for case in cases], [1, 2, 3])
        self.assertEqual(cases[1].status, "invalid_input")
        self.assertEqual(cases[2].error, "Duplicate sample_id")


if __name__ == "__main__":
    unittest.main()
