"""Random forest baseline search over a declared configuration on the train/validation partitions."""

import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
import zipfile

import joblib
import numpy as np
import sklearn
from sklearn.metrics import accuracy_score
from sklearn.model_selection import ParameterSampler

from .artifacts import sha, write_json, write_jsonl, write_text
from .data import DEFAULT_ARCHIVE, ROOT, SPLITS, TRAIN_SPLIT, VALIDATION_SPLIT, check_study_archive, iter_cases
from .feature_study import make_model, probabilities, metrics_for, labels_from_probabilities
from .random_forest import FEATURES, METHOD, load_model, predict_forest
from .scoring import LABELS, load_truth, score_predictions
from .random_forest import extract_features


def candidates_for(config):
    if type(config.get("random_candidates")) is not int or not 0 <= config["random_candidates"] <= 128:
        raise ValueError("Random candidate budget must be an integer from 0 to 128")
    if not 0 <= config["max_far"] <= 1:
        raise ValueError("FAR cap must be between zero and one")
    base = config["base_parameters"]
    options = [("reference", base)]
    for parameter, values in config["controls"].items():
        options.extend((f"control:{parameter}={value}", {**base, parameter: value}) for value in values)
    if config["random_candidates"]:
        options.extend(("seeded_combination", {**base, **overrides}) for overrides in ParameterSampler(
            config["random_space"], n_iter=config["random_candidates"], random_state=config["seed"]))
    result, seen = [], set()
    for origin, parameters in options:
        key = json.dumps(parameters, sort_keys=True)
        if key not in seen:
            seen.add(key)
            result.append({"index": len(result), "origin": origin, "parameters": deepcopy(parameters)})
    return result


def selection_key(row):
    return (row["validation"]["macro_f1"], -row["validation"]["false_accusation_rate"],
            -row["accuracy_gap"], -row["parameters"]["n_estimators"], -row["index"])


def select_best(rows, cap):
    feasible = [r for r in rows if r.get("status") == "completed"
                and r["validation"]["false_accusation_rate"] <= cap]
    if not feasible:
        raise ValueError("No completed candidate meets the FAR cap")
    return max(feasible, key=selection_key)


def git_state():
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--", "iov_diagnosis", "configs"], cwd=ROOT, text=True).strip())
        return revision + ("+uncommitted" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def run_search(archive, config_path, output, training_split=None, validation_split=None, task="T11", operator=None):
    training_split = TRAIN_SPLIT if training_split is None else training_split
    validation_split = VALIDATION_SPLIT if validation_split is None else validation_split
    if (training_split, validation_split) != (TRAIN_SPLIT, VALIDATION_SPLIT):
        raise ValueError(f"Only the development partitions {TRAIN_SPLIT}/{VALIDATION_SPLIT} may be used")
    check_study_archive(archive)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    candidates = candidates_for(config)
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use a fresh output directory; previous runs are preserved")
    output.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    now = datetime.now(timezone.utc)
    run_id = f"{task}-" + now.strftime("%Y%m%dT%H%M%S%fZ")
    manifest = {"run_id": run_id, "task": task, "experiment": "E1/B2 regularization development",
                "date_dubai": (now + timedelta(hours=4)).date().isoformat(), "operator": operator, "status": "active",
                "purpose": "exploratory train/validation selection; not final test measurement",
                "training_split": training_split, "selection_split": validation_split,
                "seed": config["seed"], "repetition": 1, "test_cases_loaded": 0,
                "command": [sys.executable, "-m", "iov_diagnosis.rf_regularization", *sys.argv[1:]],
                "python": platform.python_version(), "sklearn": sklearn.__version__,
                "hardware": platform.platform() + "; CPU; one forest worker",
                "config_sha256": sha(config_path), "archive_sha256": sha(archive),
                "contract_sha256": sha(ROOT / "configs/evidence_contract.json"),
                "label_mapping_sha256": sha(ROOT / "configs/label_mapping.json"),
                "source_sha256": {name: sha(ROOT / "iov_diagnosis" / name) for name in
                                  ("rf_regularization.py", "random_forest.py", "artifacts.py", "feature_study.py", "data.py", "evidence.py", "scoring.py")},
                "expected_candidates": len(candidates), "git_revision": git_state()}
    write_json(output / "run_manifest.json", manifest)
    write_json(output / "search_config.json", config)
    write_json(output / "candidate_plan.json", candidates)
    rows, best_model, best_row = [], None, None
    try:
        train = list(iter_cases(archive, training_split))
        val = list(iter_cases(archive, validation_split))
        train_truth = load_truth(archive, training_split)
        val_truth = load_truth(archive, validation_split)
        train_y = {r["case_id"]: r["diagnosis"] for r in train_truth}
        val_y = {r["case_id"]: r["diagnosis"] for r in val_truth}
        for cases, truth, split in ((train, train_y, training_split), (val, val_y, validation_split)):
            if len(cases) != SPLITS[split] or len({c.case_id for c in cases}) != len(cases) or {c.case_id for c in cases} != set(truth):
                raise ValueError("Partition count or identity mismatch")
        x = np.vstack([extract_features(c) for c in train])
        xv = np.vstack([extract_features(c) for c in val])
        y = np.asarray([train_y[c.case_id] for c in train])
        yv = np.asarray([val_y[c.case_id] for c in val])
        write_json(output / "case_lists.json", {training_split: [c.case_id for c in train], validation_split: [c.case_id for c in val]})
        for candidate in candidates:
            row = dict(candidate)
            fit_start = time.perf_counter()
            try:
                model = make_model(row["parameters"]).fit(x, y)
                vp = probabilities(model, xv)
                predictions = [{"case_id": c.case_id, "split": c.split, "execution_status": "completed",
                                "diagnosis": str(label), "probabilities": p.tolist(), "class_order": list(LABELS),
                                "run_id": run_id, "candidate_index": row["index"]}
                               for c, label, p in zip(val, labels_from_probabilities(vp), vp)]
                write_jsonl(output / "candidates" / f"candidate_{row['index']:03d}.jsonl", predictions)
                vm = metrics_for(yv, vp)
                train_accuracy = float(accuracy_score(y, model.predict(x)))
                row.update(status="completed", validation=vm, training_accuracy=train_accuracy,
                           accuracy_gap=train_accuracy - vm["accuracy"],
                           mean_tree_depth=float(np.mean([tree.tree_.max_depth for tree in model["forest"].estimators_])),
                           mean_tree_nodes=float(np.mean([tree.tree_.node_count for tree in model["forest"].estimators_])),
                           elapsed_s=time.perf_counter() - fit_start)
                if vm["false_accusation_rate"] <= config["max_far"] and (best_row is None or selection_key(row) > selection_key(best_row)):
                    best_row, best_model = row, model
                print(f"{row['index']+1}/{len(candidates)} {row['origin']}: train {train_accuracy:.4f}, val {vm['accuracy']:.4f}, F1 {vm['macro_f1']:.6f}, FAR {vm['false_accusation_rate']:.4f}", flush=True)
            except (ValueError, TypeError) as error:
                row.update(status="failed", error=str(error), elapsed_s=time.perf_counter() - fit_start)
                print(f"Candidate {row['index']} failed: {error}", flush=True)
            rows.append(row)
            write_json(output / "candidate_search.json", rows)
        selected = select_best(rows, config["max_far"])
        assert selected["index"] == best_row["index"]
        joblib.dump(best_model, output / "model.joblib", compress=3)
        model_config = {"version": 1, "method": METHOD, "features": FEATURES, "seed": config["seed"],
                        "parameters": selected["parameters"], "selected_candidate": selected["index"],
                        "training_split": training_split, "selection_split": validation_split,
                        "max_false_accusation_rate": config["max_far"], "objective": config["selection"],
                        "status": f"{task} development selected; freeze pending", "sklearn_version": sklearn.__version__,
                        "contract_sha256": manifest["contract_sha256"], "model_sha256": sha(output / "model.joblib"),
                        "imputation": {"strategy": "training_median", "add_indicator": True, "keep_empty_features": True},
                        "imputer_statistics": best_model["imputer"].statistics_.tolist(),
                        "missing_indicator_indices": best_model["imputer"].indicator_.features_.tolist(),
                        "training_missing_counts": np.isnan(x).sum(axis=0).tolist(),
                        "classes": best_model.classes_.tolist(), "decision": "argmax probability; sorted class order breaks ties",
                        "training_case_ids": [c.case_id for c in train], "validation_case_ids": [c.case_id for c in val]}
        write_json(output / "rf_config.json", model_config)
        reloaded, _ = load_model(output)
        final = [dict(predict_forest(c, reloaded), run_id=run_id, model_sha256=model_config["model_sha256"]) for c in val]
        write_jsonl(output / "predictions.jsonl", final)
        common, scored = score_predictions(val_truth, final)
        write_json(output / "metrics.json", common)
        write_jsonl(output / "scored_cases.jsonl", scored)
        assert abs(common["macro_f1"] - selected["validation"]["macro_f1"]) < 1e-12
        summary = {"run_id": run_id, "selected": selected, "reference": rows[0],
                   "macro_f1_improvement": selected["validation"]["macro_f1"] - rows[0]["validation"]["macro_f1"],
                   "accuracy_improvement": selected["validation"]["accuracy"] - rows[0]["validation"]["accuracy"],
                   "accuracy_gap_reduction": rows[0]["accuracy_gap"] - selected["accuracy_gap"],
                   "selection_caveat": "Repeated validation selection is optimistic; only a frozen test evaluation can establish generalization."}
        write_json(output / "summary.json", summary)
        write_text(output / "RESULTS.md", render_report(summary, rows))
        manifest.update(status="complete", completed_candidates=sum(r["status"] == "completed" for r in rows),
                        failed_candidates=sum(r["status"] != "completed" for r in rows),
                        training_cases=len(train), validation_cases=len(val), predicted_cases=len(final),
                        failed_predictions=sum(r["execution_status"] != "completed" for r in final),
                        elapsed_s=time.perf_counter() - started,
                        artifacts_sha256={str(p.relative_to(output)): sha(p) for p in output.rglob("*") if p.is_file() and p.name != "run_manifest.json"})
        write_json(output / "run_manifest.json", manifest)
        print(f"Selected candidate {selected['index']}: {selected['parameters']}", flush=True)
        return summary
    except Exception as error:
        manifest.update(status="failed", error=str(error), elapsed_s=time.perf_counter() - started)
        write_json(output / "run_manifest.json", manifest)
        raise


def render_report(summary, rows):
    lines = ["# Random forest baseline search", "", f"Run: {summary['run_id']}. Selection uses the declared validation partition; no test cases scored.", "",
             "All 43 numeric features (37 contract + 6 derived shortfall, B18) and training-fitted missing indicators retained. Models fit only the declared training partition. Selection maximizes three-class macro-F1 under 5% FAR, then lower FAR, smaller accuracy gap, fewer trees and earlier candidate. Gap is training minus validation accuracy.", "",
             f"Selected candidate: {summary['selected']['index']}. Parameters: `{json.dumps(summary['selected']['parameters'], sort_keys=True)}`.", "",
             summary["selection_caveat"], "",
             "| Index | Origin | Train accuracy | Val accuracy | Accuracy gap pp | Val macro-F1 | FAR | Recall | Parameters |",
             "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for row in sorted([r for r in rows if r["status"] == "completed"], key=selection_key, reverse=True):
        m = row["validation"]
        lines.append(f"| {row['index']} | {row['origin']} | {row['training_accuracy']:.4%} | {m['accuracy']:.4%} | {100*row['accuracy_gap']:.3f} | {m['macro_f1']:.6f} | {m['false_accusation_rate']:.4%} | {m['malicious_recall']:.4%} | {json.dumps(row['parameters'], sort_keys=True)} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/rf_regularization.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--training-split", choices=[TRAIN_SPLIT], default=TRAIN_SPLIT)
    parser.add_argument("--validation-split", choices=[VALIDATION_SPLIT], default=VALIDATION_SPLIT)
    parser.add_argument("--task", default="T11", help="Task ID recorded in the run ID and manifest")
    parser.add_argument("--operator", help="Who ran the search (recorded in the manifest)")
    args = parser.parse_args()
    try:
        run_search(args.archive, args.config, args.output_dir, args.training_split, args.validation_split, args.task, args.operator)
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"RF regularization failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
