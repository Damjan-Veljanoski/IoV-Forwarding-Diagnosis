"""Record T05 mock CLI, failure and replay checks; never calls a real model."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.diagnose import digest


def main():
    output = ROOT / "artifacts/model_adapter"
    command_records = []
    test_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(test_command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    write_text(output / "tests.log", tests.stdout + tests.stderr)
    assert tests.returncode == 0, tests.stderr
    with tempfile.TemporaryDirectory(prefix="T05-", dir=ROOT / "artifacts/local") as temp:
        folder = Path(temp)
        case_ids = ["MEDIUM_01210"]
        base = [sys.executable, "-m", "iov_diagnosis.diagnose", "--split", "medium_train",
                "--case-id", case_ids[0], "--role", "congestion"]
        traces = {}
        for name, fixture, expected, status in (("success", "ollama_abstain.json", 0, "completed"),
                                                 ("failure", "ollama_malformed.json", 1, "invalid_report")):
            command = [*base, "--mock-response", f"tests/fixtures/{fixture}", "--output-dir", str(folder / name)]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
            assert result.returncode == expected, result.stderr
            trace = json.loads((folder / name / "trace.json").read_text())
            manifest = json.loads((folder / name / "run_manifest.json").read_text())
            assert trace["origin"] == "mock" and trace["execution_status"] == status
            assert (trace["tool_calls"], trace["agent_calls"]) == (1, 1)
            for path, sha in manifest["artifacts_sha256"].items():
                assert digest(folder / name / path) == sha
            assert trace["request"]["messages"][1]["content"].find(case_ids[0]) < 0
            traces[name] = trace
            command_records.append({"command": command, "exit_code": result.returncode, "status": status,
                                    "trace_sha256": digest(folder / name / "trace.json")})
            # Keep raw observations local; preserve both success and failure attempts.
            destination = ROOT / "artifacts/local" / trace["run_id"]
            (folder / name).rename(destination)
            traces[name]["local_trace_directory"] = str(destination.relative_to(ROOT))
        success = traces["success"]
        command = [sys.executable, "-m", "iov_diagnosis.review", "--case-id", case_ids[0],
                   "--reports", str(ROOT / success["local_trace_directory"] / "reports.json"),
                   "--output", str(folder / "replay.json")]
        replay = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        assert replay.returncode == 0, replay.stderr
        reviewed = json.loads((folder / "replay.json").read_text())
        assert reviewed["report_origin"] == "mock_single_specialist"
        assert reviewed["decision"]["diagnosis"] == "insufficient_evidence"
        command_records.append({"command": command, "exit_code": replay.returncode,
                                "note": "Deterministic review of a synthetic abstention; no model calls."})
        failure_command = command.copy()
        failure_command[failure_command.index("--reports") + 1] = str(ROOT / traces["failure"]["local_trace_directory"] / "reports.json")
        failed = subprocess.run(failure_command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        assert failed.returncode == 1 and "failed specialist execution" in failed.stderr
        command_records.append({"command": failure_command, "exit_code": failed.returncode})
    write_json(output / "verification.json", {
        "task": "T05", "date_dubai": "2026-11-15", "operator": "Codex assisting Damjan",
        "status": "laptop_checks_passed; Osama real-inference acceptance pending",
        "purpose": "mock integration, not model performance", "case_ids": case_ids, "split": "medium_train",
        "gpu_inference": False, "test_cases_loaded": 0, "real_model_calls": 0,
        "synthetic_token_counts": True, "commands": command_records, "tests_command": test_command,
        "mock_run_ids": [traces[k]["run_id"] for k in ("success", "failure")],
        "runtime_s": {k: traces[k]["runtime_s"] for k in ("success", "failure")},
        "archive_sha256": success["archive_sha256"], "config_sha256": success["config_sha256"],
        "prompt_sha256": success["prompt_sha256"], "git_revision": success["git_revision"],
        "checks": {"normal_and_failure_cli": True, "role_scoping_schema_and_coverage": True,
                   "usage_limits_service_errors_and_truncation": True, "no_thinking_saved": True,
                   "mock_replay_without_model": True, "failed_execution_cannot_be_replayed_as_verdict": True,
                   "trace_artifact_hashes": True},
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in (
            ROOT / "iov_diagnosis/ollama.py", ROOT / "iov_diagnosis/diagnose.py", ROOT / "iov_diagnosis/review.py",
            ROOT / "tests/test_model_adapter.py", Path(__file__))}})
    print("T05 laptop verification passed; mock checks only; Osama real run pending")


if __name__ == "__main__":
    main()
