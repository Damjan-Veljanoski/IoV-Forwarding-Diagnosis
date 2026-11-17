"""B2 inference over projected observables; no truth or scoring access."""

import hashlib
import json
import re
import time

import joblib
import numpy as np
import sklearn

from .data import ROOT

METHOD = "random_forest"
CONTRACT = json.loads((ROOT / "configs/evidence_contract.json").read_text(encoding="utf-8"))


def feature_spec():
    """Fixed order, source paths and provenance; no data-dependent selection."""
    specs = []
    for rule in CONTRACT["fields"]:
        if "[]" in rule["path"]:
            stats = ("mean", "min", "max")
        elif rule["kind"] == "series":
            stats = (("circular_mean_deg", "observed_total_heading_change_deg")
                     if "heading_samples_deg" in rule["path"] else ("mean", "min", "max"))
        else:
            stats = ("value",)
        for stat in stats:
            specs.append({"name": rule["path"] + "::" + stat, "source_path": rule["path"],
                          "statistic": stat, "provenance": rule["provenance"], "unit": rule["unit"]})
    return specs


FEATURES = feature_spec()


def extract_features(case):
    if case.status == "invalid_input":
        raise ValueError("Invalid input envelope")
    # Remove copies shared between roles. Only allowlisted paths can enter the vector.
    observations = {item["reference"]: item for items in case.observations.values() for item in items}
    result = []
    for spec in FEATURES:
        path, stat = spec["source_path"], spec["statistic"]
        if "[]" in path:
            items = [item for reference, item in observations.items()
                     if re.sub(r"\[\d+\]", "[]", reference) == path]
            # Duplicate or unidentified monitor reports cannot inflate aggregates.
            identities = [item.get("monitor") for item in items]
            values = [item["value"] for item in items if item.get("monitor") is not None
                      and identities.count(item["monitor"]) == 1 and item["status"] == "available"]
            value = ({"mean": lambda: sum(values) / len(values), "min": lambda: min(values),
                      "max": lambda: max(values)}[stat]() if values else None)
        else:
            item = observations.get(path, {})
            value = None
            if item.get("status") in ("available", "partial"):
                value = item.get("value") if stat == "value" else item.get("summary", {}).get(stat)
        result.append(float(value) if value is not None else np.nan)
    return np.asarray(result, dtype=float)


def load_model(model_dir):
    """Load only trusted locally generated joblib artifacts, after integrity checks."""
    config = json.loads((model_dir / "rf_config.json").read_text(encoding="utf-8"))
    if config.get("method") != METHOD or config.get("features") != FEATURES:
        raise ValueError("Model feature contract does not match this implementation")
    if config.get("sklearn_version") != sklearn.__version__:
        raise ValueError("Model scikit-learn version mismatch; use the recorded environment")
    if config["contract_sha256"] != hashlib.sha256((ROOT / "configs/evidence_contract.json").read_bytes()).hexdigest():
        raise ValueError("Evidence contract hash mismatch")
    if config["model_sha256"] != hashlib.sha256((model_dir / "model.joblib").read_bytes()).hexdigest():
        raise ValueError("Model hash mismatch")
    return joblib.load(model_dir / "model.joblib"), config


def predict_forest(case, model):
    started = time.perf_counter()
    record = {"case_id": case.case_id, "split": case.split, "source_line": case.line_number,
              "method": METHOD, "execution_status": "completed", "diagnosis": None,
              "agent_calls": 0, "tool_calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    try:
        vector = extract_features(case)
        probabilities = model.predict_proba(vector.reshape(1, -1))[0]
        record.update(diagnosis=str(model.classes_[int(np.argmax(probabilities))]),
                      class_probabilities=dict(zip(model.classes_.tolist(), probabilities.tolist())),
                      missing_feature_count=int(np.isnan(vector).sum()))
    except ValueError as error:
        record.update(execution_status="invalid_input", error=str(error))
    record["runtime_s"] = time.perf_counter() - started
    return record
