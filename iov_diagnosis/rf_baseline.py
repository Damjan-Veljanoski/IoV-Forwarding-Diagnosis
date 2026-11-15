"""Train B2 on medium train, select on validation, and run a saved model."""

import argparse
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
import platform
import sys
import time
import zipfile

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

from .artifacts import write_json, write_jsonl
from .data import ROOT, SPLITS, iter_cases
from .random_forest import FEATURES, METHOD, extract_features, load_model, predict_forest
from .scoring import load_truth, score_predictions


def sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def select_candidate(candidates, max_far):
    if not 0 <= max_far <= 1:
        raise ValueError("FAR cap must be between zero and one")
    feasible = [c for c in candidates if c["false_accusation_rate"]["value"] is not None
                and c["false_accusation_rate"]["value"] <= max_far]
    if not feasible:
        raise ValueError("No random forest candidate meets the specified FAR cap")
    return max(feasible, key=lambda c: (c["macro_f1"], -c["false_accusation_rate"]["value"], -c["index"]))


def tune(archive, output, max_far=0.05):
    if not 0 <= max_far <= 1:
        raise ValueError("FAR cap must be between zero and one")
    started = time.perf_counter()
    train = list(iter_cases(archive, "medium_train"))
    validation = list(iter_cases(archive, "medium_validation"))
    # Labels are joined explicitly by ID on this supervised training side only.
    truth = load_truth(archive, "medium_train")
    labels = {r["case_id"]: r["diagnosis"] for r in truth}
    if len(train) != SPLITS["medium_train"] or len(labels) != len(train):
        raise ValueError("Training partition count mismatch")
    x = np.vstack([extract_features(case) for case in train])
    y = np.asarray([labels[case.case_id] for case in train])
    if len(validation) != SPLITS["medium_validation"]:
        raise ValueError("Validation partition count mismatch")
    xv = np.vstack([extract_features(case) for case in validation])
    vt = load_truth(archive, "medium_validation")
    candidates, models = [], []
    for index, (depth, leaf, weight) in enumerate(itertools.product((None, 12), (1, 5), (None, "balanced"))):
        params = dict(n_estimators=200, max_depth=depth, min_samples_leaf=leaf,
                      class_weight=weight, max_features="sqrt", random_state=42, n_jobs=1)
        model = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
                          ("forest", RandomForestClassifier(**params))])
        fit_started = time.perf_counter()
        model.fit(x, y)
        predictions = [{"case_id": c.case_id, "split": c.split, "diagnosis": str(label),
                        "execution_status": "completed"} for c, label in zip(validation, model.predict(xv))]
        metrics, _ = score_predictions(vt, predictions)
        candidates.append({"index": index, "parameters": params, "macro_f1": metrics["macro_f1"],
                           "false_accusation_rate": metrics["false_accusation_rate"],
                           "missed_detection_rate": metrics["missed_detection_rate"],
                           "fit_and_validation_s": time.perf_counter() - fit_started})
        models.append(model)
        print(f"Candidate {index + 1}/8: macro-F1 {metrics['macro_f1']:.6f}, FAR {metrics['false_accusation_rate']['value']:.6f}", flush=True)
    best = select_candidate(candidates, max_far)
    model = models[best["index"]]
    output.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output / "model.joblib", compress=3)
    config = {"version": 1, "method": METHOD, "features": FEATURES, "seed": 42,
              "parameters": best["parameters"], "selected_candidate": best["index"],
              "training_split": "medium_train", "selection_split": "medium_validation",
              "max_false_accusation_rate": max_far, "objective": "maximize_three_class_macro_f1",
              "tie_break": ["lower_false_accusation_rate", "earlier_candidate_index"],
              "imputation": {"strategy": "training_median", "add_indicator": True,
                             "keep_empty_features": True, "all_missing_training_column_fill": 0},
              "classes": model.classes_.tolist(), "decision": "argmax_probability; sklearn sorted class order breaks ties",
              "status": "development_selected; freeze pending T13", "sklearn_version": sklearn.__version__,
              "contract_sha256": sha(ROOT / "configs/evidence_contract.json"), "model_sha256": sha(output / "model.joblib"),
              "training_case_ids": [c.case_id for c in train], "validation_case_ids": [c.case_id for c in validation],
              "imputer_statistics": model["imputer"].statistics_.tolist(),
              "missing_indicator_indices": model["imputer"].indicator_.features_.tolist(),
              "training_missing_counts": np.isnan(x).sum(axis=0).tolist(),
              "selection_elapsed_s": time.perf_counter() - started}
    write_json(output / "rf_config.json", config)
    write_json(output / "candidate_search.json", candidates)
    return model, config


def save_run(archive, split, model, config, output, model_dir, command):
    started = time.perf_counter()
    run_id = f"T11-{split}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    predictions = []
    for case in iter_cases(archive, split):
        record = predict_forest(case, model)
        record.update(run_id=run_id, model_sha256=config["model_sha256"])
        predictions.append(record)
    write_jsonl(output / "predictions.jsonl", predictions)
    metrics, records = score_predictions(load_truth(archive, split), predictions)
    metrics.update(run_id=run_id, method=METHOD, split=split, elapsed_batch_s=time.perf_counter() - started)
    write_json(output / "metrics.json", metrics)
    write_jsonl(output / "scored_cases.jsonl", records)
    write_json(output / "run_manifest.json", {
        "run_id": run_id, "task": "T11", "experiment": "E1/B2", "operator": "Codex assisting Damjan",
        "purpose": "development" if split in ("medium_train", "medium_validation") else "evaluation",
        "split": split, "expected_cases": SPLITS[split], "predicted_cases": len(predictions),
        "failed_cases": sum(r["execution_status"] != "completed" for r in predictions),
        "method": METHOD, "seed": 42, "repetition": 1, "command": command,
        "python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor(),
        "sklearn": sklearn.__version__, "numpy": np.__version__, "joblib": joblib.__version__,
        "archive_sha256": sha(archive), "contract_sha256": config["contract_sha256"],
        "model_directory": str(model_dir), "model_sha256": config["model_sha256"],
        "config_sha256": sha(model_dir / "rf_config.json"),
        "label_mapping_sha256": sha(ROOT / "configs/label_mapping.json"),
        "source_sha256": {name: sha(ROOT / "iov_diagnosis" / name) for name in
                          ("rf_baseline.py", "random_forest.py", "data.py", "evidence.py", "scoring.py")},
        "runtime_definition": "Per case: feature projection, imputation and forest probabilities; batch includes loading, writes and scoring; selection time is separate in config.",
        "artifacts_sha256": {name: sha(output / name) for name in ("predictions.jsonl", "metrics.json", "scored_cases.jsonl")}})
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    tuning = commands.add_parser("tune")
    tuning.add_argument("--max-far", type=float, default=0.05)
    run = commands.add_parser("run")
    run.add_argument("--split", choices=SPLITS, required=True)
    run.add_argument("--model-dir", type=Path, required=True)
    for sub in (tuning, run):
        sub.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
        sub.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "tune":
            model, config = tune(args.archive, args.output_dir, args.max_far)
            split, model_dir = "medium_validation", args.output_dir
        else:
            model, config = load_model(args.model_dir)
            split, model_dir = args.split, args.model_dir
        metrics = save_run(args.archive, split, model, config, args.output_dir, model_dir,
                           [sys.executable, "-m", "iov_diagnosis.rf_baseline", *sys.argv[1:]])
        print(f"{split}: macro-F1 {metrics['macro_f1']:.6f}; FAR {metrics['false_accusation_rate']['value']}")
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Random forest failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
