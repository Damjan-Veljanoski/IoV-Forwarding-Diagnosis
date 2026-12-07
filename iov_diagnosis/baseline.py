"""Develop and run the threshold baseline with a separate evaluation-side scorer."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import zipfile

from .artifacts import write_json, write_jsonl
from .data import DEFAULT_ARCHIVE, ROOT, SPLITS, DEVELOPMENT_SPLITS, VALIDATION_SPLIT, check_baselines, check_study_archive, iter_cases
from .scoring import load_truth, score_predictions
from .threshold import METHOD, classify_counts, predict_threshold, validate_threshold


def select_candidate(candidates, max_false_accusation_rate):
    validate_threshold(max_false_accusation_rate)
    feasible = [item for item in candidates if item["false_accusation_rate"]["value"] is not None
                and item["false_accusation_rate"]["value"] <= max_false_accusation_rate]
    if not feasible:
        raise ValueError("No threshold meets the specified false-accusation cap")
    return max(feasible, key=lambda item: (
        item["macro_f1"], -item["false_accusation_rate"]["value"], item["threshold"]
    ))


def tune_threshold(archive_path, max_false_accusation_rate, validation_split=None):
    validation_split = VALIDATION_SPLIT if validation_split is None else validation_split
    if validation_split != VALIDATION_SPLIT:
        raise ValueError(f"Threshold selection requires the validation partition ({VALIDATION_SPLIT})")
    check_study_archive(archive_path)
    validate_threshold(max_false_accusation_rate)
    # Collect observables first. This module uses truth only to evaluate candidates.
    templates = [predict_threshold(case, 0.0) for case in iter_cases(archive_path, validation_split)]
    truth = load_truth(archive_path, validation_split)
    candidates = []
    for index in range(101):
        threshold = index / 100
        predictions = []
        for template in templates:
            prediction = dict(template)
            counts = prediction["observed_counts"]
            if counts is not None:
                prediction["diagnosis"] = classify_counts(counts["received"], counts["forwarded"], threshold)
            prediction["threshold"] = threshold
            predictions.append(prediction)
        metrics, _ = score_predictions(truth, predictions)
        candidates.append({"threshold": threshold, "macro_f1": metrics["macro_f1"],
                           "false_accusation_rate": metrics["false_accusation_rate"],
                           "missed_detection_rate": metrics["missed_detection_rate"]})
    best = select_candidate(candidates, max_false_accusation_rate)
    config = {
        "version": 1, "method": METHOD, "threshold": best["threshold"],
        "selection_split": validation_split, "objective": "maximize_three_class_macro_f1",
        "max_false_accusation_rate": max_false_accusation_rate,
        "threshold_grid": "0.00 to 1.00 inclusive, step 0.01",
        "comparison": "observed shortfall strictly greater than threshold",
        "tie_break": ["lower_false_accusation_rate", "higher_threshold"],
        "undefined_ratio": "insufficient_evidence", "invalid_input": "execution_failure",
        "status": "development_selected; final experiment freeze pending",
    }
    return config, candidates


def save_run(archive_path, split, config, output_dir, candidates=None):
    started = time.perf_counter()
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    run_id = f"T06-{split}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    predictions = []
    for case in iter_cases(archive_path, split):
        prediction = predict_threshold(case, config["threshold"])
        prediction.update(run_id=run_id, config_sha256=config_hash)
        predictions.append(prediction)
    # Save inference outputs before the scorer reads any ground truth.
    write_jsonl(output_dir / "predictions.jsonl", predictions)
    metrics, records = score_predictions(load_truth(archive_path, split), predictions)
    metrics.update(run_id=run_id, split=split, method=METHOD, config_sha256=config_hash,
                   elapsed_batch_s=time.perf_counter() - started)
    write_json(output_dir / "threshold_config.json", config)
    write_json(output_dir / "metrics.json", metrics)
    write_jsonl(output_dir / "scored_cases.jsonl", records)
    if candidates is not None:
        write_json(output_dir / "threshold_search.json", candidates)
    artifact_names = ["predictions.jsonl", "threshold_config.json", "metrics.json", "scored_cases.jsonl"]
    if candidates is not None:
        artifact_names.append("threshold_search.json")
    with archive_path.open("rb") as source:
        archive_hash = hashlib.file_digest(source, "sha256").hexdigest()
    write_json(output_dir / "run_manifest.json", {
        "run_id": run_id, "method": METHOD, "split": split, "config_sha256": config_hash,
        "archive_sha256": archive_hash,
        "contract_sha256": hashlib.sha256((ROOT / "configs/evidence_contract.json").read_bytes()).hexdigest(),
        "label_mapping_sha256": hashlib.sha256((ROOT / "configs/label_mapping.json").read_bytes()).hexdigest(),
        "total_cases": len(predictions), "seed": None, "deterministic": True,
        "purpose": "development" if split in DEVELOPMENT_SPLITS else "evaluation",
        "runtime_definition": "Per-case runtime covers witness tool and rule; batch runtime includes loading and scoring.",
        "artifacts_sha256": {name: hashlib.sha256((output_dir / name).read_bytes()).hexdigest() for name in artifact_names},
    })
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    tune = subparsers.add_parser("tune", help="Select a threshold on relay_validation only.")
    tune.add_argument("--max-far", type=float, default=0.05)
    tune.add_argument("--validation-split", choices=[VALIDATION_SPLIT],
                      help="The validation partition (relay_validation)")
    run = subparsers.add_parser("run", help="Predict and score a split with a saved threshold config.")
    run.add_argument("--split", choices=SPLITS, required=True)
    run.add_argument("--config", type=Path, required=True)
    for command in (tune, run):
        command.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
        command.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "tune":
            config, candidates = tune_threshold(args.archive, args.max_far, args.validation_split)
            split = config["selection_split"]
        else:
            config = json.loads(args.config.read_text(encoding="utf-8"))
            if config.get("method") != METHOD:
                raise ValueError("Configuration belongs to a different method")
            validate_threshold(config["threshold"])
            check_baselines(threshold_config=config)
            config = deepcopy(config)
            split, candidates = args.split, None
        metrics = save_run(args.archive, split, config, args.output_dir, candidates)
        print(f"{split}: threshold {config['threshold']:.2f}, macro-F1 {metrics['macro_f1']:.4f}, "
              f"FAR {metrics['false_accusation_rate']['value']}")
        print(f"Saved run artifacts to {args.output_dir}")
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Baseline failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
