"""Training-only B2 feature information, dependence and removal study (T25)."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
import zipfile

import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import mutual_info_classif
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline

from .artifacts import write_json, write_jsonl, write_text
from .data import ROOT, SPLITS, iter_cases
from .random_forest import CONTRACT, FEATURES, extract_features
from .rf_baseline import sha
from .scoring import LABELS, load_truth, score_predictions


def validate_config(config):
    if config.get("split") != "medium_train":
        raise ValueError("Feature study permits medium_train only")
    if type(config.get("folds")) is not int or config["folds"] < 2:
        raise ValueError("At least two folds are required")
    if type(config.get("permutation_repeats")) is not int or config["permutation_repeats"] < 1:
        raise ValueError("Positive permutation repeats required")
    if not config.get("mi_seeds") or config.get("mi_neighbors", 0) < 1:
        raise ValueError("MI seeds and positive neighbor count required")


def groups_for_features(features, bundles):
    paths = list(dict.fromkeys(f["source_path"] for f in features))
    groups = [{"id": f"source_{i:02d}", "kind": "source", "name": path,
               "columns": [j for j, f in enumerate(features) if f["source_path"] == path]}
              for i, path in enumerate(paths)]
    for name, fragments in bundles.items():
        columns = [i for i, f in enumerate(features) if any(fragment in f["source_path"] for fragment in fragments)]
        if not columns or len(columns) == len(features):
            raise ValueError("Evidence bundle must remove some, but not all, features")
        groups.append({"id": name, "kind": "bundle", "name": name, "columns": columns})
    return groups


def make_model(parameters):
    return Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
                     ("forest", RandomForestClassifier(**parameters))])


def probabilities(model, x):
    """Keep a single explicit class order for all saved probability vectors."""
    result = model.predict_proba(x)
    return result[:, [list(model.classes_).index(label) for label in LABELS]]


def entropy_bits(p):
    p = np.asarray(p, dtype=float)
    terms = np.zeros_like(p)
    np.log2(p, out=terms, where=p > 0)
    return -np.sum(p * terms, axis=1)


def labels_from_probabilities(p):
    order = sorted(LABELS)
    return np.asarray(order)[np.argmax(p[:, [LABELS.index(label) for label in order]], axis=1)]


def metrics_for(y, p):
    y = np.asarray(y)
    predicted = labels_from_probabilities(p)
    benign, malicious = y == "benign", y == "malicious"
    indices = np.asarray([LABELS.index(label) for label in y])
    one_hot = np.eye(len(LABELS))[indices]
    false = int(np.sum(benign & (predicted == "malicious")))
    detected = int(np.sum(malicious & (predicted == "malicious")))
    return {"cases": len(y), "accuracy": float(accuracy_score(y, predicted)),
            "macro_f1": float(f1_score(y, predicted, labels=LABELS, average="macro", zero_division=0)),
            "benign_cases": int(benign.sum()), "false_accusations": false,
            "false_accusation_rate": false / int(benign.sum()) if benign.any() else None,
            "malicious_cases": int(malicious.sum()), "malicious_detected": detected,
            "malicious_recall": detected / int(malicious.sum()) if malicious.any() else None,
            "coverage": float(np.mean(predicted != "insufficient_evidence")),
            "insufficient_evidence_rate": float(np.mean(predicted == "insufficient_evidence")),
            "mean_probability_insufficient": float(p[:, LABELS.index("insufficient_evidence")].mean()),
            "mean_entropy_bits": float(entropy_bits(p).mean()),
            "log_loss_nats": float(log_loss(y, p[:, [LABELS.index(label) for label in sorted(LABELS)]], labels=sorted(LABELS))),
            "multiclass_brier_sum": float(np.mean(np.sum((p - one_hot) ** 2, axis=1)))}


def metric_changes(baseline, altered):
    """Positive F1 loss means worse; positive entropy change means more uncertainty."""
    return {"macro_f1_loss": baseline["macro_f1"] - altered["macro_f1"],
            "accuracy_loss": baseline["accuracy"] - altered["accuracy"],
            "false_accusation_rate_increase": altered["false_accusation_rate"] - baseline["false_accusation_rate"],
            "malicious_recall_loss": baseline["malicious_recall"] - altered["malicious_recall"],
            "coverage_change": altered["coverage"] - baseline["coverage"],
            "entropy_increase_bits": altered["mean_entropy_bits"] - baseline["mean_entropy_bits"],
            "insufficient_probability_increase": altered["mean_probability_insufficient"] - baseline["mean_probability_insufficient"],
            "log_loss_increase_nats": altered["log_loss_nats"] - baseline["log_loss_nats"],
            "brier_increase": altered["multiclass_brier_sum"] - baseline["multiclass_brier_sum"]}


def permute_group(x, columns, seed):
    """One shared row permutation preserves values/missingness within the whole group."""
    result = x.copy()
    order = np.random.default_rng(seed).permutation(len(x))
    result[:, columns] = x[order][:, columns]
    return result


def discrete_mask(features):
    rules = {rule["path"]: rule for rule in CONTRACT["fields"]}
    return np.asarray([rules[f["source_path"]]["kind"] == "integer"
                       and f["statistic"] in ("value", "min", "max") for f in features])


def mutual_information(x_train, y_train, features, config, fold):
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    x = imputer.fit_transform(x_train)
    indicator_indices = imputer.indicator_.features_.tolist()
    specs = [{**f, "encoding": "numeric"} for f in features] + [
        {**features[i], "name": features[i]["name"] + "::missing", "encoding": "missing_indicator"}
        for i in indicator_indices]
    discrete = np.concatenate((discrete_mask(features), np.ones(len(indicator_indices), dtype=bool)))
    estimates = np.vstack([mutual_info_classif(x, y_train, discrete_features=discrete,
                          n_neighbors=config["mi_neighbors"], random_state=seed) / np.log(2)
                          for seed in config["mi_seeds"]])
    null_seed = config["seed"] + 10000 + fold
    null_y = np.random.default_rng(null_seed).permutation(y_train)
    null = mutual_info_classif(x, null_y, discrete_features=discrete,
                              n_neighbors=config["mi_neighbors"], random_state=config["seed"]) / np.log(2)
    counts = np.unique(y_train, return_counts=True)[1]
    target_entropy = float(entropy_bits((counts / counts.sum()).reshape(1, -1))[0])
    return [{**spec, "fold": fold, "discrete_estimator": bool(discrete[i]),
             "mi_bits_by_seed": estimates[:, i].tolist(), "mi_bits_mean": float(estimates[:, i].mean()),
             "seed_sd_bits": float(estimates[:, i].std()), "shuffled_label_mi_bits": float(null[i]),
             "above_shuffled_reference_bits": float(estimates[:, i].mean() - null[i]),
             "target_entropy_bits": target_entropy, "null_seed": null_seed} for i, spec in enumerate(specs)]


def prediction_records(case_ids, fold_of, p, condition, run_id):
    predicted = labels_from_probabilities(p)
    for i, case_id in enumerate(case_ids):
        yield {"case_id": case_id, "split": "medium_train", "fold": int(fold_of[i]),
               "condition": condition, "run_id": run_id, "execution_status": "completed",
               "diagnosis": str(predicted[i]), "class_order": list(LABELS),
               "probabilities": p[i].tolist(), "entropy_bits": float(entropy_bits(p[i:i + 1])[0])}


def run_study(archive, config_path, output):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    validate_config(config)
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use an empty output directory to preserve previous runs")
    output.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    run_id = "T25-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    manifest = {"run_id": run_id, "task": "T25", "experiment": "E1/B2 feature development",
                "date_dubai": "2026-11-15", "operator": "Codex assisting Damjan", "status": "active",
                "purpose": "exploratory training-only cross-validation; not final evaluation",
                "split": "medium_train", "seed": config["seed"], "repetition": 1,
                "command": [sys.executable, "-m", "iov_diagnosis.feature_study", *sys.argv[1:]],
                "python": platform.python_version(), "sklearn": sklearn.__version__, "numpy": np.__version__,
                "hardware": "laptop Intel Core i7-1165G7 CPU; one forest worker",
                "config_sha256": sha(config_path), "archive_sha256": sha(archive),
                "contract_sha256": sha(ROOT / "configs/evidence_contract.json"),
                "label_mapping_sha256": sha(ROOT / "configs/label_mapping.json"),
                "source_sha256": {name: sha(ROOT / "iov_diagnosis" / name) for name in
                                  ("feature_study.py", "random_forest.py", "data.py", "evidence.py", "scoring.py")},
                "base_git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "working_tree": "uncommitted T25 implementation", "validation_cases_loaded": 0, "test_cases_loaded": 0}
    write_json(output / "run_manifest.json", manifest)
    write_json(output / "study_config.json", config)
    try:
        cases = list(iter_cases(archive, "medium_train"))
        x = np.vstack([extract_features(c) for c in cases])
        case_ids = [c.case_id for c in cases]
        truth = load_truth(archive, "medium_train")
        actual = {r["case_id"]: r["diagnosis"] for r in truth}
        if len(cases) != SPLITS["medium_train"] or len(set(case_ids)) != len(cases) or set(case_ids) != set(actual):
            raise ValueError("Training case count or identity mismatch")
        y = np.asarray([actual[c] for c in case_ids])
        groups = groups_for_features(FEATURES, config["bundles"])
        write_json(output / "feature_groups.json", {"features": FEATURES, "groups": groups})
        splitter = StratifiedKFold(n_splits=config["folds"], shuffle=True, random_state=config["seed"])
        splits = list(splitter.split(x, y))
        fold_of = np.full(len(cases), -1, dtype=int)
        for fold, (_, held) in enumerate(splits):
            fold_of[held] = fold
        write_jsonl(output / "fold_cases.jsonl", [{"case_id": c, "held_out_fold": int(fold_of[i])}
                                                 for i, c in enumerate(case_ids)])
        baseline_oof = np.zeros((len(cases), len(LABELS)))
        removed_oof = {g["id"]: np.zeros_like(baseline_oof) for g in groups}
        fold_results, permutation_results, mi_rows = [], [], []
        for fold, (fit, held) in enumerate(splits):
            print(f"Fold {fold + 1}/{len(splits)}: fit {len(fit)}, held out {len(held)}", flush=True)
            model = make_model(config["parameters"]).fit(x[fit], y[fit])
            bp = probabilities(model, x[held])
            baseline_oof[held] = bp
            bm = metrics_for(y[held], bp)
            fold_results.append({"fold": fold, "condition": "baseline", "metrics": bm})
            mi_rows.extend(mutual_information(x[fit], y[fit], FEATURES, config, fold))
            write_jsonl(output / "mutual_information_folds.jsonl", mi_rows)
            for g_index, group in enumerate(groups):
                columns = group["columns"]
                for repetition in range(config["permutation_repeats"]):
                    seed = config["seed"] + fold * 100000 + g_index * 100 + repetition
                    pp = probabilities(model, permute_group(x[held], columns, seed))
                    pm = metrics_for(y[held], pp)
                    permutation_results.append({"fold": fold, "group": group["id"], "repetition": repetition,
                                                "seed": seed, "metrics": pm, "changes": metric_changes(bm, pm)})
                keep = [i for i in range(x.shape[1]) if i not in columns]
                reduced = make_model(config["parameters"]).fit(x[fit][:, keep], y[fit])
                rp = probabilities(reduced, x[held][:, keep])
                removed_oof[group["id"]][held] = rp
                rm = metrics_for(y[held], rp)
                fold_results.append({"fold": fold, "condition": group["id"], "metrics": rm,
                                     "changes": metric_changes(bm, rm), "remaining_numeric_features": len(keep)})
                print(f"  {group['id']}: F1 loss {bm['macro_f1'] - rm['macro_f1']:+.5f}, entropy change {rm['mean_entropy_bits'] - bm['mean_entropy_bits']:+.5f} bits", flush=True)
                write_jsonl(output / "fold_metrics.jsonl", fold_results)
                write_jsonl(output / "permutation_repeats.jsonl", permutation_results)
            # Durable per-fold predictions survive an interrupted later fold.
            write_jsonl(output / f"fold_{fold}_predictions.jsonl", [
                {"case_id": case_ids[i], "fold": fold, "condition": condition,
                 "class_order": list(LABELS), "probabilities": p[i].tolist()}
                for condition, p in [("baseline", baseline_oof), *removed_oof.items()] for i in held])
        bm = metrics_for(y, baseline_oof)
        write_jsonl(output / "baseline_predictions.jsonl", prediction_records(case_ids, fold_of, baseline_oof, "baseline", run_id))
        # Common scorer independently checks all three labels, ID accounting and confusion.
        baseline_records = list(prediction_records(case_ids, fold_of, baseline_oof, "baseline", run_id))
        common, _ = score_predictions(truth, baseline_records)
        assert abs(common["macro_f1"] - bm["macro_f1"]) < 1e-12
        write_json(output / "baseline_common_metrics.json", common)
        removals = []
        permutations = []
        for group in groups:
            p = removed_oof[group["id"]]
            metrics = metrics_for(y, p)
            changes = metric_changes(bm, metrics)
            paired = [r["changes"] for r in fold_results if r["condition"] == group["id"]]
            removals.append({**group, "metrics": metrics, "changes": changes,
                             "fold_change_sd": {key: float(np.std([r[key] for r in paired], ddof=1)) for key in changes}})
            write_jsonl(output / f"removed_{group['id']}_predictions.jsonl",
                        prediction_records(case_ids, fold_of, p, group["id"], run_id))
            repeated = [r["changes"] for r in permutation_results if r["group"] == group["id"]]
            permutations.append({**group, "mean_changes": {key: float(np.mean([r[key] for r in repeated])) for key in repeated[0]},
                                 "fold_repeat_sd": {key: float(np.std([r[key] for r in repeated], ddof=1)) for key in repeated[0]}})
        mi_summary = []
        for name in dict.fromkeys(row["name"] for row in mi_rows):
            rows = [r for r in mi_rows if r["name"] == name]
            mi_summary.append({"name": name, "source_path": rows[0]["source_path"], "encoding": rows[0]["encoding"],
                               "mi_bits_mean": float(np.mean([r["mi_bits_mean"] for r in rows])),
                               "fold_sd_bits": float(np.std([r["mi_bits_mean"] for r in rows], ddof=1)),
                               "shuffled_label_mi_bits_mean": float(np.mean([r["shuffled_label_mi_bits"] for r in rows])),
                               "above_shuffled_reference_bits": float(np.mean([r["above_shuffled_reference_bits"] for r in rows])),
                               "folds_present": len(rows)})
        summary = {"run_id": run_id, "baseline": bm, "target_entropy_bits_mean": float(np.mean([r["target_entropy_bits"] for r in mi_rows])),
                   "mutual_information": sorted(mi_summary, key=lambda r: r["mi_bits_mean"], reverse=True),
                   "permutation": sorted(permutations, key=lambda r: r["mean_changes"]["macro_f1_loss"], reverse=True),
                   "removal": sorted(removals, key=lambda r: r["changes"]["macro_f1_loss"], reverse=True),
                   "interpretation": "Exploratory training CV with fixed reference parameters. Positive F1 loss means harm. Positive entropy change means increased predictive uncertainty. No feature selection or fitted-model replacement was applied."}
        write_json(output / "summary.json", summary)
        report = render_report(summary)
        write_text(output / "RESULTS.md", report)
        manifest.update(status="complete", expected_cases=len(cases), predicted_cases=len(cases), failed_cases=0,
                        expected_conditions=len(groups) + 1, completed_conditions=len(groups) + 1,
                        folds=len(splits), fits=len(splits) * (len(groups) + 1),
                        permutation_evaluations=len(permutation_results), elapsed_s=time.perf_counter() - started,
                        artifacts_sha256={str(p.relative_to(output)): sha(p) for p in output.rglob("*")
                                          if p.is_file() and p.name != "run_manifest.json"})
        write_json(output / "run_manifest.json", manifest)
        print(f"Completed {run_id}: baseline OOF macro-F1 {bm['macro_f1']:.6f}", flush=True)
        return summary
    except Exception as error:
        manifest.update(status="failed", error_type=type(error).__name__, error=str(error), elapsed_s=time.perf_counter() - started)
        write_json(output / "run_manifest.json", manifest)
        raise


def render_report(summary):
    bm = summary["baseline"]
    lines = ["# Training-only feature study", "", f"Run: {summary['run_id']}. See run_manifest.json, study_config.json and fold_cases.jsonl for provenance.", "",
             f"Baseline out-of-fold accuracy {bm['accuracy']:.4%}, macro-F1 {bm['macro_f1']:.6f}, FAR {bm['false_accusations']}/{bm['benign_cases']}, malicious recall {bm['malicious_recall']:.4%}, coverage {bm['coverage']:.4%}, mean predictive entropy {bm['mean_entropy_bits']:.6f} bits.", "",
             "Three stratified folds inside medium_train, not final-test evaluation. All imputers fitted within fold. Parameters match T11; this is conditional exploratory analysis, not nested hyperparameter-selection evaluation. Entropy uses uncalibrated probabilities. Negative changes are retained. Fold/repeat SD is descriptive, not a confidence interval.", "",
             "## Marginal mutual information", "", "Numeric summaries and missing indicators are ranked separately. MI estimates overlap and must not be summed into joint information. Shuffled-label MI is a diagnostic reference, not a significance test.", "",
             "| Feature | MI bits | Shuffled-label bits | Fold SD bits |", "|---|---:|---:|---:|"]
    for row in summary["mutual_information"]:
        lines.append(f"| {row['name']} | {row['mi_bits_mean']:.6f} | {row['shuffled_label_mi_bits_mean']:.6f} | {row['fold_sd_bits']:.6f} |")
    lines += ["", "## Source-group permutation", "", "Mean changes across three held-out folds and five seeded repeats. Joint row permutation preserves the group's internal summaries and missingness but can break relationships with other evidence.", "",
              "| Group | Macro-F1 loss | Fold/repeat SD | Entropy increase bits |", "|---|---:|---:|---:|"]
    for row in summary["permutation"]:
        lines.append(f"| {row['name']} | {row['mean_changes']['macro_f1_loss']:+.6f} | {row['fold_repeat_sd']['macro_f1_loss']:.6f} | {row['mean_changes']['entropy_increase_bits']:+.6f} |")
    lines += ["", "## Removal and retraining", "", "Changes compare pooled predictions for the same 7,000 out-of-fold cases. Source fields remove all their summaries and any associated imputer indicators. Bundle comparisons overlap and their importance cannot be added.", "",
              "| Removed group | Macro-F1 loss | Fold delta SD | Entropy increase bits | FAR change pp | Recall loss pp |", "|---|---:|---:|---:|---:|---:|"]
    for row in summary["removal"]:
        c = row["changes"]
        lines.append(f"| {row['name']} | {c['macro_f1_loss']:+.6f} | {row['fold_change_sd']['macro_f1_loss']:.6f} | {c['entropy_increase_bits']:+.6f} | {100*c['false_accusation_rate_increase']:+.3f} | {100*c['malicious_recall_loss']:+.3f} |")
    lines += ["", "No feature subset was promoted. Any shortlist must be explicitly compared on validation before T13; T11's fitted model, evidence tools and arbiter remain unchanged. Internal folds are row-stratified, so they do not establish generalization to unseen relays. This experiment does not measure agent uncertainty or prove which observations cause malicious behavior.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/feature_study.json")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        run_study(args.archive, args.config, args.output_dir)
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Feature study failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
