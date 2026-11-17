"""Shared forest feature-study helpers: probabilities, metrics, grouped permutation and mutual information.

Used by rf_regularization (probabilities) and by the relay_train feature study in scripts/run_feature_study.py."""

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import mutual_info_classif
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.pipeline import Pipeline

from .random_forest import CONTRACT
from .scoring import LABELS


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
