"""Reconcile T26 search, rescore candidates and replay the selected pipeline."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.data import iter_cases
from iov_diagnosis.random_forest import FEATURES, extract_features, load_model
from iov_diagnosis.rf_baseline import sha
from iov_diagnosis.rf_regularization import select_best, candidates_for
from iov_diagnosis.feature_study import probabilities
from iov_diagnosis.scoring import LABELS, load_truth, score_predictions


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def main():
    folder = ROOT / "artifacts/random_forest/regularization"
    manifest = json.loads((folder / "run_manifest.json").read_text())
    summary = json.loads((folder / "summary.json").read_text())
    config = json.loads((folder / "search_config.json").read_text())
    rows = json.loads((folder / "candidate_search.json").read_text())
    assert manifest["status"] == "complete" and manifest["test_cases_loaded"] == 0
    assert manifest["expected_candidates"] == manifest["completed_candidates"] == len(rows) == 66
    assert manifest["failed_candidates"] == manifest["failed_predictions"] == 0
    for name, digest in manifest["artifacts_sha256"].items():
        assert sha(folder / name) == digest, name
    for name, digest in manifest["source_sha256"].items():
        assert sha(ROOT / "iov_diagnosis" / name) == digest, name
    assert sha(ROOT / "configs/rf_regularization.json") == manifest["config_sha256"]
    audit = json.loads((ROOT / "artifacts/data/dataset_manifest.json").read_text())
    assert sha(ROOT / "Monitoring-Dataset 2.zip") == audit["archive_sha256"] == manifest["archive_sha256"]
    assert candidates_for(config) == json.loads((folder / "candidate_plan.json").read_text())
    assert select_best(rows, config["max_far"])["index"] == summary["selected"]["index"]
    truth = load_truth(ROOT / "Monitoring-Dataset 2.zip", "medium_validation")
    for row in rows:
        saved = records(folder / "candidates" / f"candidate_{row['index']:03d}.jsonl")
        common, _ = score_predictions(truth, saved)
        assert abs(common["macro_f1"] - row["validation"]["macro_f1"]) < 1e-12
        assert abs(common["accuracy"]["value"] - row["validation"]["accuracy"]) < 1e-12
        assert common["false_accusation_rate"]["value"] == row["validation"]["false_accusation_rate"]
    # Original and new reference must have exactly matched validation outputs.
    original = records(ROOT / "artifacts/random_forest/validation/predictions.jsonl")
    reference = records(folder / "candidates/candidate_000.jsonl")
    assert [(r["case_id"], r["diagnosis"]) for r in original] == [(r["case_id"], r["diagnosis"]) for r in reference]
    np.testing.assert_allclose([[r["class_probabilities"][label] for label in LABELS] for r in original],
                               [r["probabilities"] for r in reference], rtol=0, atol=0)
    model, mc = load_model(folder)
    assert mc["features"] == FEATURES
    train = list(iter_cases(ROOT / "Monitoring-Dataset 2.zip", "medium_train"))
    val = list(iter_cases(ROOT / "Monitoring-Dataset 2.zip", "medium_validation"))
    x = np.vstack([extract_features(c) for c in train])
    xv = np.vstack([extract_features(c) for c in val])
    actual = {r["case_id"]: r["diagnosis"] for r in load_truth(ROOT / "Monitoring-Dataset 2.zip", "medium_train")}
    y = np.asarray([actual[c.case_id] for c in train])
    assert np.mean(model.predict(x) == y) == summary["selected"]["training_accuracy"]
    medians = [float(np.median(c[~np.isnan(c)])) if (~np.isnan(c)).any() else 0 for c in x.T]
    np.testing.assert_equal(model["imputer"].statistics_, medians)
    saved = records(folder / "predictions.jsonl")
    pp = probabilities(model, xv)
    np.testing.assert_allclose(pp, [[r["class_probabilities"][label] for label in LABELS] for r in saved], rtol=0, atol=0)
    common, _ = score_predictions(truth, saved)
    assert common["macro_f1"] == summary["selected"]["validation"]["macro_f1"]
    baseline_config = json.loads((ROOT / "artifacts/random_forest/validation/rf_config.json").read_text())
    assert sha(ROOT / "artifacts/random_forest/validation/model.joblib") == baseline_config["model_sha256"]
    test_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    tests = subprocess.run(test_command, cwd=ROOT, capture_output=True, text=True)
    write_text(folder / "tests.log", tests.stdout + tests.stderr)
    assert tests.returncode == 0, tests.stderr
    with tempfile.TemporaryDirectory() as temp:
        bad = Path(temp) / "bad.json"
        bad.write_text(json.dumps({**config, "random_candidates": -1}))
        failure_command = [sys.executable, "-m", "iov_diagnosis.rf_regularization", "--config", str(bad),
                           "--archive", str(Path(temp) / "absent.zip"), "--output-dir", str(Path(temp) / "output")]
        failure = subprocess.run(failure_command, cwd=ROOT, capture_output=True, text=True)
        assert failure.returncode == 1 and "candidate budget" in failure.stderr and not (Path(temp) / "output").exists()
        write_text(folder / "failure.log", failure.stdout + failure.stderr)
    write_json(folder / "verification.json", {
        "task": "T26", "run_id": manifest["run_id"], "date_dubai": "2026-11-15", "status": "passed",
        "command": [sys.executable, "scripts/verify_rf_regularization.py"], "tests_command": test_command,
        "failure_command": failure_command, "failure_exit_code": failure.returncode,
        "checks": {"all_hashes_and_original_archive_match": True, "all_66_candidates_rescored": True,
                   "selection_reproduced": True, "original_reference_predictions_and_probabilities_match_exactly": True,
                   "saved_model_replay_and_training_accuracy_match": True, "train_only_medians_match": True,
                   "original_model_preserved": True, "invalid_budget_rejected_before_data_access": True},
        "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in (Path(__file__), ROOT / "tests/test_rf_regularization.py")}})
    print("T26 verification passed: 66 candidates rescored, reference matched, model replayed, training gap verified")


if __name__ == "__main__":
    main()
