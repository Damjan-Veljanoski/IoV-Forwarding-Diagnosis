"""Verify T11 saved development artifacts without accessing any test partition."""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json, write_text
from iov_diagnosis.data import iter_cases
from iov_diagnosis.random_forest import extract_features, load_model
from iov_diagnosis.rf_baseline import select_candidate, sha
from iov_diagnosis.scoring import LABELS, load_truth, score_predictions


def main():
    folder = ROOT / "artifacts/random_forest/validation"
    checks = {}
    commands = []
    for args, expected, log in [
        (["-m", "unittest", "discover", "-s", "tests", "-v"], 0, "tests.log"),
        (["-m", "iov_diagnosis.rf_baseline", "run", "--split", "medium_validation",
          "--model-dir", str(folder), "--output-dir", "artifacts/local/rf-validation-replay"], 0, "replay.log"),
        (["-m", "iov_diagnosis.rf_baseline", "tune", "--max-far", "-1",
          "--output-dir", "artifacts/local/rf-invalid-cap"], 1, "failure.log"),
    ]:
        result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
        write_text(folder.parent / log, result.stdout + result.stderr)
        commands.append({"command": [sys.executable, *args], "exit_code": result.returncode, "log": log})
        assert result.returncode == expected, result.stderr
    checks["suite_replay_and_failure_cli"] = True
    predictions = [json.loads(line) for line in (folder / "predictions.jsonl").read_text().splitlines()]
    replay = [json.loads(line) for line in (ROOT / "artifacts/local/rf-validation-replay/predictions.jsonl").read_text().splitlines()]
    assert [(p["case_id"], p["diagnosis"], p["class_probabilities"]) for p in predictions] == [
        (p["case_id"], p["diagnosis"], p["class_probabilities"]) for p in replay]
    checks["saved_model_replays_all_1000_probabilities_and_labels"] = True
    metrics = json.loads((folder / "metrics.json").read_text())
    truth = load_truth(ROOT / "Monitoring-Dataset 2.zip", "medium_validation")
    independent, _ = score_predictions(truth, predictions)
    assert independent["macro_f1"] == metrics["macro_f1"]
    actual = {r["case_id"]: r["diagnosis"] for r in truth}
    y = [actual[p["case_id"]] for p in predictions]
    yp = [p["diagnosis"] for p in predictions]
    assert abs(f1_score(y, yp, labels=LABELS, average="macro", zero_division=0) - metrics["macro_f1"]) < 1e-12
    assert abs(accuracy_score(y, yp) - metrics["accuracy"]["value"]) < 1e-12
    checks["independent_sklearn_macro_f1"] = True
    matrix = confusion_matrix(y, yp, labels=LABELS).tolist()
    assert matrix == [row[:3] for row in metrics["confusion_matrix"]["counts"]]
    checks["independent_confusion_matrix"] = matrix
    model, config = load_model(folder)
    train = list(iter_cases(ROOT / "Monitoring-Dataset 2.zip", "medium_train"))
    x = np.vstack([extract_features(c) for c in train])
    expected_medians = [float(np.median(column[~np.isnan(column)])) if (~np.isnan(column)).any() else 0
                        for column in x.T]
    np.testing.assert_equal(model["imputer"].statistics_, expected_medians)
    assert config["training_case_ids"] == [c.case_id for c in train]
    assert config["validation_case_ids"] == [p["case_id"] for p in predictions]
    checks["training_only_medians_and_case_lists"] = True
    candidates = json.loads((folder / "candidate_search.json").read_text())
    assert select_candidate(candidates, .05)["index"] == config["selected_candidate"]
    checks["selection_reproduced"] = True
    manifest = json.loads((folder / "run_manifest.json").read_text())
    for name, digest in manifest["artifacts_sha256"].items():
        assert sha(folder / name) == digest
    assert sha(ROOT / "Monitoring-Dataset 2.zip") == manifest["archive_sha256"]
    checks["run_hashes_match"] = True
    # Deliberate corruption must be rejected before unpickling; never mutate the real model.
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as temporary:
        bad = Path(temporary)
        write_json(bad / "rf_config.json", config)
        (bad / "model.joblib").write_bytes(b"invalid model")
        try:
            load_model(bad)
        except ValueError as error:
            assert "Model hash mismatch" in str(error)
        else:
            raise AssertionError("Corrupt model accepted")
    checks["corrupt_model_rejected_before_deserialization"] = True
    write_json(folder.parent / "verification.json", {
        "task": "T11", "date_dubai": "2026-11-15", "status": "passed",
        "operator": "Codex assisting Damjan", "run_id": manifest["run_id"],
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "working_tree": "uncommitted T11 implementation", "commands": commands,
        "checks": checks, "feature_count": len(config["features"]), "training_cases": len(train),
        "validation_cases": len(predictions), "test_diagnosis_scoring": False,
        "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in
                          (ROOT / "iov_diagnosis/random_forest.py", ROOT / "iov_diagnosis/rf_baseline.py",
                           Path(__file__), ROOT / "tests/test_random_forest.py")}})
    print("T11 verification passed")


if __name__ == "__main__":
    main()
