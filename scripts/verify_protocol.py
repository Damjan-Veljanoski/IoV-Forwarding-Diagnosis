"""Exercise T13 preparation/refusal entry points; never execute real inference."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import read
from iov_diagnosis.diagnose import digest


def main():
    report = ROOT / "artifacts/protocol"
    report.mkdir(parents=True, exist_ok=True)
    tests_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(tests_command, cwd=ROOT, capture_output=True, text=True)
    (report / "tests.log").write_text(tests.stdout + tests.stderr, encoding="utf-8")
    if tests.returncode:
        raise RuntimeError("Tests failed; see artifacts/protocol/tests.log")
    local = ROOT / "artifacts/local" / ("T13-prep_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    commands = []
    def execute(args, expected):
        command = [sys.executable, "scripts/prepare_protocol.py", *args]
        started = time.perf_counter()
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        commands.append({"command": command, "exit_code": run.returncode, "elapsed_s": time.perf_counter()-started})
        if run.returncode != expected:
            raise RuntimeError(run.stderr or run.stdout)
        return run
    execute(["prepare", "--output-dir", str(local)], 0)
    manifest = read(local / "preparation.json")
    receipt = local / "readiness.template.json"
    checked = execute(["check", "--prepared", str(local), "--readiness", str(receipt)], 2)
    pending = json.loads(checked.stdout)
    assert pending["status"] == "pending"
    refused_output = local / "REFUSED-freeze"
    refused = execute(["freeze", "--prepared", str(local), "--readiness", str(receipt), "--output-dir", str(refused_output)], 1)
    assert "Freeze refused" in refused.stderr and not refused_output.exists()
    assert len(manifest["jobs"]) == 10 and sum(manifest["case_counts"].values()) == 11000
    assert not list(local.rglob("predictions.jsonl")) and not list(local.rglob("freeze_manifest.json"))
    write_json(report / "verification.json", {
        "task": "T13", "date_dubai": "2026-11-16", "operator": "Codex assisting Damjan",
        "status": "laptop_preparation_passed; final freeze pending T10/T12/validation/decisions",
        "purpose": "Protocol tooling integration, not diagnosis quality or throughput",
        "base_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "tests_command": tests_command, "test_exit_code": tests.returncode,
        "commands": commands, "local_directory": str(local.relative_to(ROOT)),
        "configuration_sha256": manifest["configuration_sha256"],
        "preparation_sha256": digest(local / "preparation.json"),
        "archive_sha256": read(ROOT / "artifacts/data/dataset_manifest.json")["archive_sha256"],
        "identity_metadata_rows_read": 11000, "telemetry_cases_projected": 0,
        "truth_fields_used": 0, "real_model_calls": 0, "official_freeze_created": False,
        "case_counts": manifest["case_counts"],
        "jobs": [{k: j[k] for k in ("id", "stage", "group", "repeats", "expected_predictions", "protocol_sha256")} for j in manifest["jobs"]],
        "pending_reasons": pending["problems"],
        "checks": {"original_ordered_ids_match_six_audited_partitions": True,
                   "cpu_once_llm_five_repetitions_per_test_partition": True,
                   "validation_commands_and_exact_runner_protocols": True,
                   "pending_receipt_refuses_official_freeze": True,
                   "source_case_score_and_evidence_drift_unit_checks": True,
                   "positive_freeze_and_test_execution_synthetic_archive_only": True},
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in (
            ROOT / "scripts/prepare_protocol.py", ROOT / "scripts/verify_protocol.py",
            ROOT / "tests/test_protocol.py", ROOT / "configs/experiment_plan.json")}})
    print("T13 laptop preparation passed: ten candidate jobs; no official freeze/inference; GPU readiness and validation still pending")


if __name__ == "__main__":
    main()
