"""Evaluation-side truth loading, matched accounting and three-class metrics."""

from collections import Counter
import json
from pathlib import Path
import zipfile

from .data import SPLITS, DEFAULT_ARCHIVE, ROOT, member
from .validation import validate_numeric


LABELS = ("benign", "malicious", "insufficient_evidence")
FAILURE = "failure"


def load_truth(archive_path, split):
    """Read only scoring identifiers and labels; inference never imports this module."""
    if split not in SPLITS:
        raise ValueError(f"Unknown split: {split}")
    mapping = json.loads((ROOT / "configs/label_mapping.json").read_text(encoding="utf-8"))["mapping"]
    truth = []
    seen = set()
    with zipfile.ZipFile(archive_path) as archive:
        if member(split) not in archive.namelist():
            raise ValueError(f"Split {split} is not in this archive")
        with archive.open(member(split)) as source:
            for line_number, line in enumerate(source, 1):
                try:
                    row = json.loads(line)
                    case_id = row["sample_id"]
                    behavior = row["ground_truth"]["true_behavior"]
                    diagnosis = mapping[behavior]
                    if not isinstance(case_id, str) or not case_id or case_id in seen:
                        raise ValueError("Invalid or repeated case ID")
                except (ValueError, TypeError, KeyError) as error:
                    raise ValueError(f"Unscorable truth at line {line_number} in {split}") from error
                seen.add(case_id)
                truth.append({"case_id": case_id, "split": split, "source_line": line_number,
                              "diagnosis": diagnosis, "detailed_label": behavior})
    return truth


def rate(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def score_predictions(truth, predictions):
    if not truth:
        raise ValueError("Cannot score an empty evaluation set")
    expected = {}
    for item in truth:
        if not isinstance(item, dict) or not isinstance(item.get("case_id"), str):
            raise ValueError("Truth records must be objects with string case IDs")
        if item["diagnosis"] not in LABELS or item["case_id"] in expected:
            raise ValueError("Truth labels must be known and case IDs unique")
        expected[item["case_id"]] = item
    by_id = {}
    for item in predictions:
        if not isinstance(item, dict) or not isinstance(item.get("case_id"), str):
            raise ValueError("Prediction records must be objects with string case IDs")
        case_id = item.get("case_id")
        if case_id not in expected or case_id in by_id:
            raise ValueError("Predictions contain an unexpected or duplicate case ID")
        actual_split = item.get("split")
        if actual_split is not None and actual_split != expected[case_id].get("split"):
            raise ValueError("Prediction split disagrees with the truth manifest")
        by_id[case_id] = item

    columns = (*LABELS, FAILURE)
    matrix = {label: Counter({column: 0 for column in columns}) for label in LABELS}
    records = []
    failures = Counter()
    costs = {name: [] for name in ("runtime_s", "agent_calls", "tool_calls", "prompt_tokens", "completion_tokens")}
    for case_id, actual in expected.items():
        prediction = by_id.get(case_id)
        status = "missing_prediction" if prediction is None else prediction.get("execution_status", "invalid_output")
        if not isinstance(status, str):
            status = "invalid_output"
        diagnosis = None if prediction is None else prediction.get("diagnosis")
        if status == "completed" and diagnosis not in LABELS:
            status = "invalid_output"
        column = diagnosis if status == "completed" else FAILURE
        matrix[actual["diagnosis"]][column] += 1
        if column == FAILURE:
            failures[status] += 1
        records.append({"case_id": case_id, "truth": actual["diagnosis"], "prediction": column,
                        "execution_status": status})
        if prediction is not None:
            for name, values in costs.items():
                value = prediction.get(name)
                try:
                    if value is None:
                        continue
                    validate_numeric(value, {"path": name, "kind": "number", "minimum": 0})
                    values.append(value)
                except ValueError:
                    continue

    total = len(truth)
    per_class = {}
    correct = sum(matrix[label][label] for label in LABELS)
    for label in LABELS:
        true_positive = matrix[label][label]
        support = sum(matrix[label].values())
        predicted = sum(matrix[row][label] for row in LABELS)
        precision = true_positive / predicted if predicted else 0.0
        recall = true_positive / support if support else 0.0
        per_class[label] = {
            "precision": precision, "recall": recall,
            "f1": 2 * true_positive / (support + predicted) if support + predicted else 0.0,
            "support": support,
        }
    decided = sum(matrix[row][column] for row in LABELS for column in ("benign", "malicious"))
    uncertain = sum(matrix[row]["insufficient_evidence"] for row in LABELS)
    failed = sum(failures.values())
    benign_total = sum(matrix["benign"].values())
    malicious_total = sum(matrix["malicious"].values())
    metrics = {
        "total_cases": total,
        "received_predictions": len(predictions),
        "confusion_matrix": {"rows": list(LABELS), "columns": list(columns),
                             "counts": [[matrix[row][column] for column in columns] for row in LABELS]},
        "per_class": per_class,
        "macro_f1": sum(item["f1"] for item in per_class.values()) / len(LABELS),
        "accuracy": rate(correct, total),
        "false_accusation_rate": rate(matrix["benign"]["malicious"], benign_total),
        "missed_detection_rate": rate(malicious_total - matrix["malicious"]["malicious"], malicious_total),
        "coverage": rate(decided, total),
        "insufficient_evidence_rate": rate(uncertain, total),
        "failure_rate": rate(failed, total),
        "quality_on_decided_cases": rate(matrix["benign"]["benign"] + matrix["malicious"]["malicious"], decided),
        "malicious_outcomes": dict(matrix["malicious"]),
        "failure_reasons": dict(failures),
        "zero_denominator_convention": "Per-class precision/recall/F1 use 0; undefined rates use null.",
        "cost": {name: {"total_observed": sum(values), "mean_observed": sum(values) / len(values) if values else None,
                        "measured_cases": len(values), "unmeasured_cases": total - len(values)}
                 for name, values in costs.items()},
    }
    assert decided + uncertain + failed == total
    return metrics, records


def main():
    import argparse
    import sys

    from .artifacts import write_json, write_jsonl

    parser = argparse.ArgumentParser(description="Score saved predictions against one original split.")
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=SPLITS, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        destinations = [args.output_dir / "metrics.json", args.output_dir / "scored_cases.jsonl"]
        if args.predictions.resolve() in [path.resolve() for path in destinations]:
            raise ValueError("Scoring outputs would overwrite the input predictions")
        with args.predictions.open(encoding="utf-8") as source:
            predictions = [json.loads(line) for line in source]
        metrics, records = score_predictions(load_truth(args.archive, args.split), predictions)
        write_json(args.output_dir / "metrics.json", metrics)
        write_jsonl(args.output_dir / "scored_cases.jsonl", records)
        print(f"Scored {metrics['total_cases']} cases; macro-F1 {metrics['macro_f1']:.4f}")
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Scoring failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
