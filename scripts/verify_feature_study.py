"""Reconcile T25 artifacts and independently rescore every removal condition."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.feature_study import entropy_bits, labels_from_probabilities, metrics_for
from iov_diagnosis.rf_baseline import sha
from iov_diagnosis.scoring import LABELS, load_truth, score_predictions


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def main():
    folder = ROOT / "artifacts/feature_importance/training_cv"
    manifest = json.loads((folder / "run_manifest.json").read_text())
    summary = json.loads((folder / "summary.json").read_text())
    assert manifest["status"] == "complete"
    assert manifest["test_cases_loaded"] == manifest["validation_cases_loaded"] == 0
    checks = {}
    for name, digest in manifest["artifacts_sha256"].items():
        assert sha(folder / name) == digest, name
    for name, digest in manifest["source_sha256"].items():
        assert sha(ROOT / "iov_diagnosis" / name) == digest, name
    assert sha(ROOT / "configs/feature_study.json") == manifest["config_sha256"]
    assert sha(ROOT / "Monitoring-Dataset 2.zip") == manifest["archive_sha256"]
    audit = json.loads((ROOT / "artifacts/data/dataset_manifest.json").read_text())
    assert audit["archive_sha256"] == manifest["archive_sha256"]
    checks["all_artifact_source_config_and_original_archive_hashes_match"] = True
    folds = read_jsonl(folder / "fold_cases.jsonl")
    by_id = {r["case_id"]: r["held_out_fold"] for r in folds}
    assert len(folds) == len(by_id) == 7000
    assert set(by_id.values()) == {0, 1, 2}
    truth = load_truth(ROOT / "Monitoring-Dataset 2.zip", "medium_train")
    actual = {r["case_id"]: r["diagnosis"] for r in truth}
    assert set(by_id) == set(actual)
    checks["every_training_case_held_out_exactly_once"] = True
    conditions = [("baseline_predictions.jsonl", summary["baseline"])] + [
        (f"removed_{r['id']}_predictions.jsonl", r["metrics"]) for r in summary["removal"]]
    for name, expected in conditions:
        predictions = read_jsonl(folder / name)
        assert len(predictions) == len({r["case_id"] for r in predictions}) == 7000
        assert all(r["fold"] == by_id[r["case_id"]] and r["execution_status"] == "completed" for r in predictions)
        assert all(r["class_order"] == list(LABELS) for r in predictions)
        p = np.asarray([r["probabilities"] for r in predictions])
        np.testing.assert_allclose(p.sum(axis=1), 1, atol=1e-12)
        assert np.all((p >= 0) & (p <= 1))
        assert labels_from_probabilities(p).tolist() == [r["diagnosis"] for r in predictions]
        np.testing.assert_allclose(entropy_bits(p), [r["entropy_bits"] for r in predictions], atol=1e-12)
        y = np.asarray([actual[r["case_id"]] for r in predictions])
        recalculated = metrics_for(y, p)
        for key, value in recalculated.items():
            assert abs(value - expected[key]) < 1e-12, (name, key)
        common, _ = score_predictions(truth, predictions)
        assert abs(common["macro_f1"] - expected["macro_f1"]) < 1e-12
        for key in ("accuracy", "false_accusation_rate", "coverage", "insufficient_evidence_rate"):
            assert abs(common[key]["value"] - expected[key]) < 1e-12
    checks["all_24_conditions_rescored_and_probability_entropy_checks_passed"] = True
    permuted = read_jsonl(folder / "permutation_repeats.jsonl")
    assert len(permuted) == len({(r["fold"], r["group"], r["repetition"]) for r in permuted}) == 345
    assert manifest["fits"] == 72 and manifest["completed_conditions"] == 24
    checks["72_fits_345_permutations_and_all_conditions_reconciled"] = True
    mi_rows = read_jsonl(folder / "mutual_information_folds.jsonl")
    numeric = [r for r in mi_rows if r["encoding"] == "numeric"]
    assert len(numeric) == len({(r["name"], r["fold"]) for r in numeric}) == 37 * 3
    for row in summary["mutual_information"]:
        contributing = [r for r in mi_rows if r["name"] == row["name"]]
        assert len(contributing) == row["folds_present"]
        assert abs(np.mean([r["mi_bits_mean"] for r in contributing]) - row["mi_bits_mean"]) < 1e-12
    checks["37_numeric_mi_features_in_all_folds_and_indicator_rankings_reconciled"] = True
    tests_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    result = subprocess.run(tests_command, cwd=ROOT, capture_output=True, text=True)
    write_text(folder.parent / "tests.log", result.stdout + result.stderr)
    assert result.returncode == 0, result.stderr
    with tempfile.TemporaryDirectory() as temporary:
        config = json.loads((folder / "study_config.json").read_text())
        config["split"] = "medium_test"
        invalid = Path(temporary) / "invalid.json"
        invalid.write_text(json.dumps(config))
        failure_command = [sys.executable, "-m", "iov_diagnosis.feature_study", "--config", str(invalid),
                           "--archive", str(Path(temporary) / "absent.zip"), "--output-dir", str(Path(temporary) / "output")]
        failure = subprocess.run(failure_command, cwd=ROOT, capture_output=True, text=True)
        write_text(folder.parent / "failure.log", failure.stdout + failure.stderr)
        assert failure.returncode == 1 and "medium_train only" in failure.stderr
        assert not (Path(temporary) / "output").exists()
    checks["nontraining_configuration_cli_rejected_before_archive_or_output_access"] = True
    write_json(folder.parent / "verification.json", {
        "task": "T25", "date_dubai": "2026-11-15", "status": "passed", "run_id": manifest["run_id"],
        "operator": "Codex assisting Damjan", "verification_command": [sys.executable, "scripts/verify_feature_study.py"],
        "tests_command": tests_command, "tests_exit_code": result.returncode,
        "failure_command": failure_command, "failure_exit_code": failure.returncode,
        "checks": checks, "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in
                          (ROOT / "tests/test_feature_study.py", Path(__file__))}})
    print("T25 verification passed: 7,000 cases x 24 conditions; 72 fits; 345 permutations")


if __name__ == "__main__":
    main()
