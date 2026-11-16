"""T10 matched runner/CPU/comparator/ablation/resume/scoring checks; LLMs mocked."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.batch import read
from iov_diagnosis.data import load_case
from iov_diagnosis.diagnose import digest
from iov_diagnosis.evidence import EVIDENCE_TOOLS
from iov_diagnosis.random_forest import load_model, predict_forest
from iov_diagnosis.threshold import predict_threshold


def main():
    report = ROOT / "artifacts/batch"
    local = ROOT / "artifacts/local" / ("T10-check_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    (local / "inputs").mkdir(parents=True)
    commands = []
    def execute(args, expected):
        command = [sys.executable, "-m", *args]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        commands.append({"command": command, "exit_code": result.returncode})
        if result.returncode != expected:
            raise AssertionError(result.stdout + result.stderr)
        return result
    tests_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(tests_command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    write_text(report / "tests.log", tests.stdout + tests.stderr)
    assert tests.returncode == 0, tests.stderr
    case_id = "MEDIUM_01210"
    reports = read(ROOT / "artifacts/decision/controlled_reports.json")["reports"]
    case_list, spec = local / "inputs/cases.json", local / "inputs/mock.json"
    write_json(case_list, [case_id])
    fixture = {"version": 1, "origin": "synthetic_T10_contract_check", "cases": {case_id: {
        "collaborative": {"origin": "controlled_no_inference", "first": {role: {"report": report} for role, report in reports.items()}},
        "single": {"diagnosis": "benign", "confidence": .9, "evidence_cited": [], "rationale": "Synthetic comparator fixture; no model inference."}}}}
    write_json(spec, fixture)
    folder = local / "matched"
    base = ["iov_diagnosis.batch", "--cases", str(case_list), "--mock-spec", str(spec),
            "--repeats", "2", "--output-dir", str(folder)]
    execute([*base, "--max-new", "3"], 2)
    before = {p.name: digest(p) for p in (folder / "records").glob("*.json")}
    execute([*base, "--resume"], 0)
    manifest = read(folder / "run_manifest.json")
    assert manifest["status"] == "complete" and manifest["terminal_predictions"] == manifest["expected_predictions"] == 8
    assert manifest["failed_predictions"] == 0
    for name, sha in before.items(): assert digest(folder / "records" / name) == sha
    all_before = {p.name: digest(p) for p in (folder / "records").glob("*.json")}
    execute([*base, "--resume"], 0)
    assert {p.name: digest(p) for p in (folder / "records").glob("*.json")} == all_before
    assert len(list((folder / "cases").glob("*/attempt_*"))) == 8
    assert read(folder / "run_manifest.json")["operations"][-1]["already_terminal"] == 8
    rows = [json.loads(line) for line in (folder / "predictions.jsonl").read_text().splitlines()]
    case = load_case(ROOT / "Monitoring-Dataset 2.zip", "medium_train", case_id)
    model_cfg = read(ROOT / "configs/diagnosis.json")
    for row in rows:
        assert row["case_id"] == case_id
        assert digest(folder / "cases" / row["case_key"] / "attempt_000001/trace.json") == row["trace_sha256"]
        trace = read(folder / "cases" / row["case_key"] / "attempt_000001/trace.json")
        if row["method"] == "single_agent":
            request = trace["request"]
            evidence = json.loads(request["messages"][1]["content"])
            assert request["options"] == model_cfg["options"] and request["model"] == model_cfg["model"]
            assert all(evidence["views"][role] == tool(case) for role, tool in EVIDENCE_TOOLS.items())
            assert row["agent_calls"] == 1 and row["prompt_tokens"] is None
        if row["method"] in ("collaborative", "verifier_off"):
            assert trace["verifier_enabled"] == (row["method"] == "collaborative")
            assert all(a["trace"]["request"]["options"] == model_cfg["options"] for a in trace["attempts"])
            if row["method"] == "verifier_off":
                assert trace["corrections"] == []
                assert all(v["verification"] == 1 and v["passed_citations"] == [] for v in trace["verified_reports"].values())
    for method in ("threshold", "random_forest"):
        assert len([r for r in rows if r["method"] == method]) == 1
    threshold = read(ROOT / "artifacts/baseline/validation/threshold_config.json")["threshold"]
    assert next(r for r in rows if r["method"] == "threshold")["diagnosis"] == predict_threshold(case, threshold)["diagnosis"]
    forest = load_model(ROOT / "artifacts/random_forest/regularization")[0]
    assert next(r for r in rows if r["method"] == "random_forest")["diagnosis"] == predict_forest(case, forest)["diagnosis"]
    execute(["iov_diagnosis.batch_score", "--run-dir", str(folder)], 0)
    scored = folder / read(folder / "scores/latest.json")["directory"]
    assert len(read(scored / "summary.json")) == 8
    assert all("mock integration" in read(p)["purpose"] for p in scored.glob("*/rep_*/metrics.json"))
    changed = deepcopy_json(model_cfg); changed["options"]["seed"] = 43
    write_json(local / "inputs/changed_model.json", changed)
    refused = execute([*base, "--resume", "--model-config", str(local / "inputs/changed_model.json")], 1)
    assert "identical protocol" in refused.stderr
    assert {p.name: digest(p) for p in (folder / "records").glob("*.json")} == all_before
    denied = local / "unfrozen_test"
    refused = execute(["iov_diagnosis.batch", "--cases", str(case_list), "--methods", "threshold", "--split", "medium_test", "--output-dir", str(denied)], 1)
    assert "frozen protocol" in refused.stderr and not denied.exists()
    # A separately identified failure run must retain failed terminals on resume.
    bad_fixture = deepcopy_json(fixture); bad_fixture["cases"][case_id]["single"] = {"bad": True}
    bad_path = local / "inputs/invalid_single.json"; write_json(bad_path, bad_fixture)
    failure_dir = local / "failure"
    failed_base = ["iov_diagnosis.batch", "--cases", str(case_list), "--methods", "single_agent", "--mock-spec", str(bad_path), "--output-dir", str(failure_dir)]
    execute(failed_base, 0)  # Batch completed accounting; the inference result is failed.
    failure_manifest = read(failure_dir / "run_manifest.json")
    assert failure_manifest["failed_predictions"] == 1 and failure_manifest["successful_predictions"] == 0
    failed_hash = {p.name: digest(p) for p in (failure_dir / "records").glob("*.json")}
    execute([*failed_base, "--resume"], 0)
    assert {p.name: digest(p) for p in (failure_dir / "records").glob("*.json")} == failed_hash
    execute(["iov_diagnosis.batch_score", "--run-dir", str(failure_dir)], 0)
    failure_score = failure_dir / read(failure_dir / "scores/latest.json")["directory"]
    assert read(failure_score / "single_agent/rep_000/metrics.json")["failure_rate"]["value"] == 1
    write_json(report / "verification.json", {
        "task": "T10", "date_dubai": "2026-11-15", "operator": "Codex assisting Damjan",
        "status": "laptop_checks_passed; Osama live matched acceptance pending",
        "purpose": "mock comparator/runner integration, not model performance", "case_ids": [case_id],
        "split": "medium_train", "real_model_calls": 0, "gpu_inference": False,
        "validation_cases_loaded": 0, "official_test_cases_loaded": 0,
        "run_id": manifest["run_id"], "failure_run_id": failure_manifest["run_id"],
        "protocol_sha256": manifest["protocol_sha256"], "local_directory": str(local.relative_to(ROOT)),
        "archive_sha256": manifest["protocol"]["inputs_sha256"]["archive"],
        "tests_command": tests_command, "commands": commands,
        "checks": {"all_five_methods_and_cpu_reference_predictions": True, "matched_case_ids_options_and_two_repeats": True,
                   "cpu_once_llm_twice_eight_terminal_keys": True, "resume_without_reexecution": True,
                   "crash_recovery_and_interrupted_failure_unit_tests": True, "neutral_verifier_variant_guard_retained": True,
                   "separate_scoring_failure_denominators": True, "protocol_drift_and_test_guard": True,
                   "single_writer_and_trace_integrity_unit_tests": True},
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in (
            ROOT / "iov_diagnosis/batch.py", ROOT / "iov_diagnosis/batch_score.py", ROOT / "iov_diagnosis/single.py",
            ROOT / "iov_diagnosis/diagnose.py", ROOT / "iov_diagnosis/workflow.py", ROOT / "tests/test_batch.py", Path(__file__))}})
    print("T10 laptop verification passed: five methods, matched repeats, resume, CPU references, separate scoring and failures; live checks pending Osama")


def deepcopy_json(value):
    return json.loads(json.dumps(value))


if __name__ == "__main__":
    main()
