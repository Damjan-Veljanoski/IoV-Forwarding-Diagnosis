"""B2 inference over projected observables; no truth or scoring access."""

import hashlib
import json
import re
import time

import joblib
import numpy as np
import sklearn

from collections import Counter

from .data import ROOT
from .decision import citation_index
from .evidence import EVIDENCE_TOOLS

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


LOCAL = "raw_sources.watchdog_direct_observation"
OTHER = "raw_sources.other_watchdog_query"
# Refinement B18: shortfall quantities the collaborative system receives as evidence, adopted for B2 on the declared
# relay_train-only check (artifacts/dev/rf_feature_check_v1). Missing stays NaN for the training-fitted imputer.
DERIVED = [
    ("local_shortfall", LOCAL + ".observed_shortfall_fraction", "local watchdog observed shortfall fraction"),
    ("counter_shortfall", OTHER + ".upstream_sent_counter|downstream_received_counter",
     "1 - downstream_received_counter / upstream_sent_counter (undefined when upstream is 0)"),
    ("neighbor_shortfall_mean", OTHER + ".watchdog_reports[].observed_shortfall_fraction", "mean over fresh, uniquely identified neighbor reports"),
    ("neighbor_shortfall_min", OTHER + ".watchdog_reports[].observed_shortfall_fraction", "min over fresh, uniquely identified neighbor reports"),
    ("neighbor_shortfall_max", OTHER + ".watchdog_reports[].observed_shortfall_fraction", "max over fresh, uniquely identified neighbor reports"),
    ("fresh_neighbor_reports", OTHER + ".watchdog_reports[].report_age_s", "count of fresh, uniquely identified neighbor reports with a shortfall"),
]
FEATURES = feature_spec() + [{"name": "derived::" + name, "source_path": path, "statistic": "derived",
                              "provenance": "derived_from_allowlisted_observations", "unit": "fraction" if "shortfall" in name else "count",
                              "definition": definition} for name, path, definition in DERIVED]


def derived_features(case):
    """Shortfall quantities from the witness view; duplicate or unidentified monitors and stale reports are excluded."""
    view = EVIDENCE_TOOLS["witness"](case)
    index = citation_index(view)
    duration = index.get("window.duration_s")
    up, down = index.get(OTHER + ".upstream_sent_counter"), index.get(OTHER + ".downstream_received_counter")
    counter = 1 - down / up if up and down is not None else None
    monitors = {item["reference"].rsplit(".", 1)[0]: item["monitor"] for item in view["observations"]
                if item.get("monitor") and "watchdog_reports[" in item["reference"]}
    counts = Counter(monitors.values())
    fresh = [index[prefix + ".observed_shortfall_fraction"] for prefix, monitor in sorted(monitors.items())
             if counts[monitor] == 1 and duration is not None and index.get(prefix + ".report_age_s") is not None
             and index[prefix + ".report_age_s"] <= duration and index.get(prefix + ".observed_shortfall_fraction") is not None]
    values = [index.get(LOCAL + ".observed_shortfall_fraction"), counter,
              sum(fresh) / len(fresh) if fresh else None, min(fresh) if fresh else None, max(fresh) if fresh else None,
              len(fresh)]
    return [np.nan if v is None else float(v) for v in values]


def extract_features(case):
    if case.status == "invalid_input":
        raise ValueError("Invalid input envelope")
    # Remove copies shared between roles. Only allowlisted paths can enter the vector.
    observations = {item["reference"]: item for items in case.observations.values() for item in items}
    result = []
    for spec in FEATURES:
        if spec["statistic"] == "derived":
            continue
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
    return np.asarray(result + derived_features(case), dtype=float)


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
