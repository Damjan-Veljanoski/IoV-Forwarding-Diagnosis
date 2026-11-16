"""Mock T09 CLI branches, correction/rollback and failure-closed verification."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.data import load_case
from iov_diagnosis.decision import diagnose_reports, load_policy
from iov_diagnosis.diagnose import digest
from iov_diagnosis.specialists import ROLES
from iov_diagnosis.workflow import build_graph


def main():
    output = ROOT / "artifacts/orchestration"
    (ROOT / "artifacts/local").mkdir(parents=True, exist_ok=True)
    tests_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(tests_command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    write_text(output / "tests.log", tests.stdout + tests.stderr)
    assert tests.returncode == 0, tests.stderr
    write_text(output / "workflow.mmd", build_graph().get_graph().draw_mermaid())
    fixture = json.loads((ROOT / "artifacts/decision/controlled_reports.json").read_text())
    base = {"origin": "synthetic_controlled", "first": {role: {"report": report} for role, report in fixture["reports"].items()}}
    no_debate = deepcopy(base); no_debate["first"]["witness"]["report"]["score"] = .6
    rollback = deepcopy(base)
    rollback["first"]["link"]["report"]["evidence_cited"][0]["field"] = "invalid_first_citation"
    rollback["correction"] = {"link": deepcopy(base["first"]["link"])}
    revised = deepcopy(base["first"]["link"]["report"])
    revised["score"] = .2
    revised["evidence_cited"] = [{"field": "raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms",
                                  "value": 151.17, "supports": "link", "stance": "opposes"}]
    rollback["debate"] = {"link": {"report": revised}}
    failure = {"origin": "synthetic_service_loss", "first": {role: {"error": "service_unavailable"} for role in ROLES}}
    workflow = json.loads((ROOT / "configs/orchestration.json").read_text())
    specifications = [("debate", base, workflow, 0, "completed", 8),
                      ("direct", no_debate, workflow, 0, "completed", 4),
                      ("correction_rollback", rollback, workflow, 0, "completed", 9),
                      ("service_failure", failure, workflow, 1, "failed", 8),
                      ("call_budget", base, {**workflow, "max_calls": 4}, 1, "call_limit", 4)]
    records = []
    case = load_case(ROOT / "Monitoring-Dataset 2.zip", "medium_train", "MEDIUM_01210")
    policy = load_policy()
    with tempfile.TemporaryDirectory(prefix="T09-", dir=ROOT / "artifacts/local") as temporary:
        folder = Path(temporary)
        for name, script, limits, exit_code, status, calls in specifications:
            script_path, config_path = folder / f"{name}.json", folder / f"{name}_config.json"
            write_json(script_path, script); write_json(config_path, limits)
            command = [sys.executable, "-m", "iov_diagnosis.collaborate", "--case-id", case.case_id,
                       "--mock-script", str(script_path), "--workflow", str(config_path), "--output-dir", str(folder / name)]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
            assert completed.returncode == exit_code, completed.stderr
            trace = json.loads((folder / name / "trace.json").read_text())
            manifest = json.loads((folder / name / "run_manifest.json").read_text())
            assert trace["execution_status"] == status and trace["agent_calls"] == calls
            assert trace["origin"] == "mock" and trace["debate_rounds"] <= 1
            assert trace["budget"]["reserved_tokens"] <= limits["max_total_tokens"]
            for path, sha in manifest["artifacts_sha256"].items():
                assert digest(folder / name / path) == sha
            for attempt in trace["attempts"]:
                request = attempt["trace"].get("request")
                if not request:
                    continue
                user = json.loads(request["messages"][1]["content"])
                assert case.case_id not in request["messages"][1]["content"]
                assert user["view"]["role"] == attempt["role"]
                if attempt["phase"] == "debate":
                    for peer in user["orchestration_context"]["peers"]:
                        assert set(peer) == {"cause", "score", "passed_citations"}
            if status == "completed":
                independent = diagnose_reports(case, trace["reports"], policy)["decision"]
                assert independent["diagnosis"] == trace["diagnosis"]
                assert independent["cause_support"] == trace["decision"]["cause_support"]
                assert trace["diagnosis"] == "benign"  # Controlled reports, not model accuracy.
            else:
                assert trace["diagnosis"] is None
                assert trace["simulated_ledger_event"]["reputation_loss"] == "0"
                assert trace["simulated_ledger_event"]["payment_withheld"] == "0"
            if name == "correction_rollback":
                assert len(trace["corrections"]) == 1 and trace["corrections"][0]["accepted"]
                revision = next(r for r in trace["revisions"] if r["role"] == "link")
                assert not revision["accepted"] and revision["reason"] == "changed_score_without_verified_own_view_citation"
                assert trace["reports"]["link"]["score"] == .1
            if name == "direct":
                assert trace["debate_rounds"] == 0
            destination = ROOT / "artifacts/local" / trace["run_id"]
            (folder / name).rename(destination)
            # Retain actual inputs next to the run so replay does not need temp files.
            write_json(destination / "mock_script.json", script)
            write_json(destination / "workflow_config.json", limits)
            records.append({"command": command, "exit_code": completed.returncode, "scenario": name,
                            "run_id": trace["run_id"], "local_directory": str(destination.relative_to(ROOT)),
                            "status": status, "agent_calls": calls, "runtime_s": trace["runtime_s"],
                            "trace_sha256": digest(destination / "trace.json")})
    write_json(output / "verification.json", {
        "task": "T09", "date_dubai": "2026-11-15", "operator": "Codex assisting Damjan",
        "status": "laptop_checks_passed; Osama real-model acceptance pending",
        "purpose": "mock integration only, not model performance", "case_ids": [case.case_id], "split": "medium_train",
        "real_model_calls": 0, "gpu_inference": False, "validation_cases_loaded": 0, "test_cases_loaded": 0,
        "tests_command": tests_command, "commands": records,
        "git_revision": manifest["git_revision"], "archive_sha256": manifest["archive_sha256"],
        "model_config_sha256": digest(ROOT / "configs/diagnosis.json"),
        "workflow_config_sha256": digest(ROOT / "configs/orchestration.json"),
        "checks": {"langgraph_conditional_correction_and_debate": True, "strict_margin_boundary": True,
                   "correction_cap_and_single_debate": True, "frozen_filtered_peer_context": True,
                   "changed_score_without_own_citation_rollback": True, "own_view_reverification": True,
                   "call_turn_token_deadline_limits": True, "late_responses_do_not_mutate_result": True,
                   "malformed_json_truncation_timeout_service_loss": True, "failures_no_verdict_or_penalty": True,
                   "independent_final_arbitration": True, "artifact_hashes": True},
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in (
            ROOT / "iov_diagnosis/workflow.py", ROOT / "iov_diagnosis/collaborate.py", ROOT / "iov_diagnosis/diagnose.py",
            ROOT / "iov_diagnosis/decision.py", ROOT / "tests/test_workflow.py", Path(__file__))}})
    print("T09 laptop verification passed: direct/debate/correction/rollback/failure/budget paths; real acceptance pending Osama")


if __name__ == "__main__":
    main()
