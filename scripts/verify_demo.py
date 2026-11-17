"""Exercise T19 capture, offline playback, refusal paths and browser controls."""

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import read
from iov_diagnosis.diagnose import digest
from scripts.check_demo_browser import check_browser


def main():
    report = ROOT / "artifacts/demo"; report.mkdir(parents=True, exist_ok=True)
    tests_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(tests_command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    (report / "tests.log").write_text(tests.stdout+tests.stderr, encoding="utf-8")
    if tests.returncode: raise RuntimeError("Tests failed; see artifacts/demo/tests.log")
    local = ROOT / "artifacts/local" / ("T19-check_"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    local.mkdir(parents=True)
    fixture = read(ROOT / "artifacts/decision/controlled_reports.json")
    base = {"origin": "synthetic_T19_demo", "first": {role: {"report": value} for role, value in fixture["reports"].items()}}
    uncertain = deepcopy(base)
    for item in uncertain["first"].values(): item["report"].update(score=0., confidence=0., abstain=True, evidence_cited=[])
    failure = {"origin": "synthetic_T19_service_loss", "first": {role: {"error": "service_unavailable"} for role in base["first"]}}
    rollback = deepcopy(base)
    rollback["first"]["link"]["report"]["evidence_cited"][0]["field"] = "invalid_first_citation"
    rollback["correction"] = {"link": deepcopy(base["first"]["link"])}
    revised = deepcopy(base["first"]["link"]["report"]); revised["score"] = .2
    revised["evidence_cited"] = [{"field": "raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms", "value": 151.17, "supports": "link", "stance": "opposes"}]
    rollback["debate"] = {"link": {"report": revised}}
    commands = []
    def execute(args, expected):
        command = [sys.executable, "scripts/demo.py", *args]; started = time.perf_counter()
        run = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        commands.append({"command": command, "exit_code": run.returncode, "elapsed_s": time.perf_counter()-started})
        if run.returncode != expected: raise RuntimeError(run.stderr or run.stdout)
        return run
    sources = {}
    for name, script, expected in (("supported", base, 0), ("uncertain", uncertain, 0), ("failure", failure, 1), ("correction_rollback", rollback, 0)):
        path = local / (name+".json"); write_json(path, script)
        execute(["run", "--mode", "mock", "--case-id", "MEDIUM_01210", "--mock-script", str(path), "--output-dir", str(local / name)], expected)
        sources[name] = local / name / "source"
    trace = read(sources["correction_rollback"] / "trace.json")
    assert trace["corrections"] and trace["debate_rounds"] == 1
    assert any(not r["accepted"] and r["reason"] == "changed_score_without_verified_own_view_citation" for r in trace["revisions"])
    gallery = local / "gallery"
    args = ["replay"]
    for name in ("correction_rollback", "uncertain", "failure"): args += ["--run-dir", str(sources[name])]
    before = {str(p): digest(p) for source in sources.values() for p in source.glob("*.json")}
    execute([*args, "--output-dir", str(gallery)], 0)
    assert before == {str(p): digest(p) for source in sources.values() for p in source.glob("*.json")}
    cases = read(gallery / "replay.json")["cases"]
    assert [(c["status"], c["diagnosis"]) for c in cases] == [("completed", "benign"), ("completed", "insufficient_evidence"), ("failed", None)]
    tampered = local / "tampered"; shutil.copytree(sources["supported"], tampered)
    with (tampered / "trace.json").open("a") as stream: stream.write(" ")
    execute(["replay", "--run-dir", str(tampered), "--output-dir", str(local / "REFUSED-replay")], 1)
    assert not (local / "REFUSED-replay").exists()
    browser = check_browser(gallery / "index.html", local / "browser")
    assert not subprocess.check_output(["git", "diff", "HEAD", "--", "iov_diagnosis", "prompts", "configs/diagnosis.json", "configs/orchestration.json", "configs/decision_policy.json"], cwd=ROOT).strip()
    write_json(report / "verification.json", {
        "task": "T19", "date_dubai": "2026-11-17", "operator": "Codex assisting Damjan",
        "status": "laptop_demo_and_mock_rehearsal_passed; Osama live-model rehearsal/slide-version acceptance pending",
        "purpose": "Mock training-case demo integration and browser QA, not measured diagnosis quality or GPU performance",
        "base_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "tests_command": tests_command, "test_exit_code": tests.returncode, "commands": commands,
        "local_directory": str(local.relative_to(ROOT)), "gallery": str((gallery / "index.html").relative_to(ROOT)),
        "case_ids": ["MEDIUM_01210"], "split": "medium_train", "origins": ["mock"],
        "real_model_calls": 0, "validation_cases_loaded": 0, "official_test_cases_loaded": 0,
        "checks": {"capture_and_offline_replay_success_uncertainty_failure": True, "correction_and_unsupported_revision_rollback": True,
                   "source_hash_and_metadata_tamper_refusal": True, "replay_without_archive_server_scorer_or_ledger_writes": True,
                   "batch_verifier_off_replay_unit_check": True, "escaped_HTML_and_no_raw_prompts_or_thinking": True,
                   "capture_timeout_does_not_promote_partial_trace": True, "inference_fingerprints_unchanged": True},
        "runs": {name: {"run_id": read(path / "run_manifest.json")["run_id"], "status": read(path / "prediction.json")["execution_status"],
                        "manifest_sha256": digest(path / "run_manifest.json")} for name, path in sources.items()},
        "browser": browser, "gallery_manifest_sha256": digest(gallery / "demo_manifest.json"),
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in (ROOT / "scripts/demo.py", ROOT / "scripts/check_demo_browser.py", Path(__file__),
            ROOT / "tests/test_demo.py", ROOT / "configs/demo.json", ROOT / "assets/demo/style.css", ROOT / "assets/demo/viewer.js")}})
    print("T19 laptop demo passed: offline gallery, mock capture/rollback/failure, integrity refusal and browser controls; live rehearsal pending Osama")


if __name__ == "__main__":
    main()
