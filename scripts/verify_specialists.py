"""T07 mock acceptance: real training evidence plus synthetic missing/failure cases."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.data import load_case
from iov_diagnosis.diagnose import digest
from iov_diagnosis.evidence import EVIDENCE_TOOLS
from iov_diagnosis.specialists import ROLES
import zipfile


def main():
    output = ROOT / "artifacts/specialists"
    (ROOT / "artifacts/local").mkdir(parents=True, exist_ok=True)
    tests_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(tests_command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    write_text(output / "tests.log", tests.stdout + tests.stderr)
    assert tests.returncode == 0, tests.stderr
    records = []
    with tempfile.TemporaryDirectory(prefix="T07-", dir=ROOT / "artifacts/local") as temporary:
        folder = Path(temporary)
        fixture = ROOT / "artifacts/decision/controlled_reports.json"
        controlled = json.loads(fixture.read_text())
        bad = json.loads(fixture.read_text())
        bad["reports"]["congestion"]["coverage"] = .5
        failure_fixture = folder / "failure.json"
        write_json(failure_fixture, bad)
        missing_id = "SYNTHETIC_MISSING_CAUSAL"
        synthetic = folder / "synthetic.zip"
        with zipfile.ZipFile(synthetic, "w") as z:
            telemetry = {"window": {"start_s": 0, "end_s": 10, "duration_s": 10}, "raw_sources": {}}
            z.writestr("Monitoring-Dataset/medium_train_sft.jsonl", json.dumps({"sample_id": missing_id,
                       "messages": [{"role": "user", "content": json.dumps(telemetry)}]}) + "\n")
        missing_fixture = folder / "missing.json"
        write_json(missing_fixture, {"origin": "synthetic_missing_evidence", "reports": {
            role: {"agent": role, "cause": report["cause"], "score": 0., "confidence": 0., "coverage": 0.,
                   "abstain": True, "evidence_cited": [], "rationale": "Synthetic unavailable-data fixture."}
            for role, report in controlled["reports"].items()}})
        specifications = [("supported", ROOT / "Monitoring-Dataset 2.zip", "MEDIUM_01210", fixture, 0, "completed"),
                          ("missing", synthetic, missing_id, missing_fixture, 0, "completed"),
                          ("failure", ROOT / "Monitoring-Dataset 2.zip", "MEDIUM_01210", failure_fixture, 1, "partial_failure")]
        saved = {}
        for name, archive, case_id, reports_file, expected_exit, status in specifications:
            command = [sys.executable, "-m", "iov_diagnosis.specialists", "--archive", str(archive),
                       "--split", "medium_train", "--case-id", case_id, "--mock-reports", str(reports_file),
                       "--output-dir", str(folder / name)]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
            assert result.returncode == expected_exit, result.stderr
            trace = json.loads((folder / name / "trace.json").read_text())
            manifest = json.loads((folder / name / "run_manifest.json").read_text())
            assert trace["execution_status"] == status and trace["origin"] == "mock"
            assert list(trace["roles"]) == list(ROLES)
            assert trace["agent_calls"] == trace["tool_calls"] == 4
            assert trace["final_relay_verdict"] is None and trace["prompt_tokens"] is None
            for path, sha in manifest["artifacts_sha256"].items():
                assert digest(folder / name / path) == sha
            case = load_case(archive, "medium_train", case_id)
            loss_summaries = []
            for role in ROLES:
                role_trace = trace["roles"][role]
                request = role_trace["request"]
                user = json.loads(request["messages"][1]["content"])
                assert case_id not in request["messages"][1]["content"]
                assert user["view"] == EVIDENCE_TOOLS[role](case)
                loss_summaries.append(user["view"]["loss_summary"])
            assert all(summary == loss_summaries[0] for summary in loss_summaries)
            if name == "supported":
                assert all(r["assessed"] and r["verification"] == 1 for r in trace["verified_reports"].values())
                assert not trace["correction_requested"]
            if name == "missing":
                assert all(r["abstain"] and r["coverage"] == 0 for r in trace["reports"].values())
                assert all(not r["assessed"] for r in trace["verified_reports"].values())
            if name == "failure":
                assert trace["role_failures"] == {"congestion": "invalid_report"}
                assert len(trace["reports"]) == 3
            destination = ROOT / "artifacts/local" / trace["run_id"]
            (folder / name).rename(destination)
            saved[name] = (destination, trace)
            records.append({"command": command, "exit_code": result.returncode, "run_id": trace["run_id"],
                            "case_id": case_id, "case_kind": "synthetic" if name == "missing" else "real training evidence, synthetic reports",
                            "status": status, "local_trace_directory": str(destination.relative_to(ROOT)),
                            "runtime_s": trace["runtime_s"], "trace_sha256": digest(destination / "trace.json")})
        # Show integration with deterministic review, without invoking debate or a model.
        command = [sys.executable, "-m", "iov_diagnosis.review", "--case-id", "MEDIUM_01210", "--reports",
                   str(saved["supported"][0] / "reports.json"), "--output", str(folder / "review.json")]
        review = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        assert review.returncode == 0, review.stderr
        reviewed = json.loads((folder / "review.json").read_text())
        assert reviewed["report_origin"] == "mock_four_specialist_first_round"
        assert all(r["assessed"] for r in reviewed["verified_reports"].values())
        records.append({"command": command, "exit_code": 0, "purpose": "controlled deterministic review; not real diagnosis performance"})
        command[command.index("--reports") + 1] = str(saved["failure"][0] / "reports.json")
        failure = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        assert failure.returncode == 1 and "failed specialist execution" in failure.stderr
        records.append({"command": command, "exit_code": 1, "purpose": "partial failure cannot become completed replay verdict"})
    write_json(output / "verification.json", {
        "task": "T07", "date_dubai": "2026-11-15", "operator": "Codex assisting Damjan",
        "status": "laptop_checks_passed; real-model acceptance pending Osama",
        "purpose": "mock first-round integration, not diagnosis performance", "gpu_inference": False,
        "real_model_calls": 0, "test_cases_loaded": 0, "validation_cases_loaded": 0,
        "tests_command": tests_command, "commands": records,
        "config_sha256": saved["supported"][1]["config_sha256"],
        "workflow_sha256": saved["supported"][1]["workflow_sha256"],
        "prompt_sha256": saved["supported"][1]["prompt_sha256"],
        "archive_sha256": saved["supported"][1]["archive_sha256"],
        "git_revision": saved["supported"][1]["git_revision"],
        "checks": {"four_distinct_own_views_common_loss_and_supported_citations": True,
                   "missing_causal_data_abstention": True, "partial_failure_status_retained": True,
                   "artifact_hashes": True, "mock_deterministic_review": True,
                   "failed_replay_rejected": True, "no_peer_context_or_final_workflow_verdict": True},
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in (
            ROOT / "iov_diagnosis/specialists.py", ROOT / "iov_diagnosis/diagnose.py", ROOT / "iov_diagnosis/ollama.py",
            ROOT / "tests/test_specialists.py", Path(__file__))}})
    print("T07 laptop checks passed: four supported scopes, missing-data abstention and partial-failure traces; Osama live run pending")


if __name__ == "__main__":
    main()
