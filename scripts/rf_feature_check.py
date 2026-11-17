"""B2 feature check on relay_train only (development; validation is never read).

Fits the reference forest (configs/rf_regularization.json base parameters) on the fit half of relays and scores
the held-out check half (relay halves from scripts/train_analysis.py), for the current 37 features and for the
current features plus derived ratios that the collaborative system already receives as shortfall fractions:
local observed shortfall, upstream-sent vs downstream-received counter shortfall, mean/min/max neighbor shortfall
over fresh uniquely identified reports, and the number of fresh neighbor reports. It also reports grouped
permutation importance (macro-F1 drop on the check half, 10 repeats, groups shuffled together) for the
augmented set. Criterion declared here before running: adopt the derived features for B2 only if check-half
macro-F1 improves by at least 0.01 without a higher false-accusation rate.
"""

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.metrics import f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, iter_cases  # noqa: E402
from iov_diagnosis.decision import citation_index  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import FEATURES, extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

OTHER = "raw_sources.other_watchdog_query."
DERIVED = ["derived::local_shortfall", "derived::counter_shortfall", "derived::neighbor_shortfall_mean",
           "derived::neighbor_shortfall_min", "derived::neighbor_shortfall_max", "derived::fresh_neighbor_reports"]


def derived(case):
    index = citation_index(EVIDENCE_TOOLS["witness"](case))
    duration = index.get("window.duration_s")
    local = index.get("raw_sources.watchdog_direct_observation.observed_shortfall_fraction")
    up, down = index.get(OTHER + "upstream_sent_counter"), index.get(OTHER + "downstream_received_counter")
    counter = (1 - down / up) if up and down is not None else None
    prefixes = sorted({k.rsplit(".", 1)[0] for k in index if "watchdog_reports[" in k})
    fresh = [p for p in prefixes if index.get(p + ".report_age_s") is not None and duration is not None
             and index[p + ".report_age_s"] <= duration and index.get(p + ".observed_shortfall_fraction") is not None]
    values = [index[p + ".observed_shortfall_fraction"] for p in fresh]
    row = [local, counter, np.mean(values) if values else None, min(values) if values else None,
           max(values) if values else None, len(fresh)]
    return np.asarray([np.nan if v is None else float(v) for v in row])


def far(truth, pred):
    benign = truth == "benign"
    return float(((pred == "malicious") & benign).sum() / benign.sum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t["diagnosis"] for t in load_truth(DEFAULT_ARCHIVE, "relay_train")}
    cases = list(iter_cases(DEFAULT_ARCHIVE, "relay_train"))
    base = np.vstack([extract_features(c) for c in cases])
    extra = np.vstack([derived(c) for c in cases])
    y = np.asarray([truth[c.case_id] for c in cases])
    fit = np.asarray([halves[c.case_id] == "fit" for c in cases])
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    names = [f["name"] for f in FEATURES]
    results = {}
    for label, x, columns in (("current", base, names), ("augmented", np.hstack([base, extra]), names + DERIVED)):
        model = make_model(params).fit(x[fit], y[fit])
        pred = model.predict(x[~fit])
        results[label] = {"features": len(columns), "check_macro_f1": f1_score(y[~fit], pred, average="macro"),
                          "check_far": far(y[~fit], pred), "check_accuracy": float((pred == y[~fit]).mean())}
        if label == "augmented":
            groups = {"rssi_series": [i for i, n in enumerate(columns) if "rssi" in n and "watchdog_reports" not in n],
                      "queue_and_drop": [i for i, n in enumerate(columns) if "queue" in n],
                      "forwarding_delay": [i for i, n in enumerate(columns) if "delay" in n],
                      "mobility": [i for i, n in enumerate(columns) if any(k in n for k in ("speed", "heading", "route_change"))],
                      "local_counts": [i for i, n in enumerate(columns) if "watchdog_direct_observation.packets" in n],
                      "upstream_downstream_counters": [i for i, n in enumerate(columns) if "_counter" in n],
                      "neighbor_reports": [i for i, n in enumerate(columns) if "watchdog_reports" in n],
                      "derived_local_shortfall": [columns.index("derived::local_shortfall")],
                      "derived_counter_shortfall": [columns.index("derived::counter_shortfall")],
                      "derived_neighbor_shortfall": [i for i, n in enumerate(columns) if n.startswith("derived::neighbor") or n == "derived::fresh_neighbor_reports"],
                      "window_duration": [i for i, n in enumerate(columns) if "duration" in n]}
            rng = np.random.default_rng(630)
            baseline = results[label]["check_macro_f1"]
            importance = {}
            for group, idx in groups.items():
                drops = []
                for _ in range(10):
                    shuffled = x[~fit].copy()
                    order = rng.permutation(shuffled.shape[0])
                    shuffled[:, idx] = shuffled[order][:, idx]
                    drops.append(baseline - f1_score(y[~fit], model.predict(shuffled), average="macro"))
                importance[group] = {"mean_macro_f1_drop": float(np.mean(drops)), "sd": float(np.std(drops)), "columns": len(idx)}
            results[label]["grouped_permutation_importance"] = dict(sorted(importance.items(), key=lambda kv: -kv[1]["mean_macro_f1_drop"]))
    gain = results["augmented"]["check_macro_f1"] - results["current"]["check_macro_f1"]
    decision = "adopt_derived" if gain >= 0.01 and results["augmented"]["check_far"] <= results["current"]["check_far"] else "keep_current"
    report = {"purpose": "relay_train-only B2 feature check; validation not read", "criterion": __doc__.strip().split("Criterion declared here before running: ")[1],
              "results": results, "macro_f1_gain": gain, "decision": decision}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for label, r in results.items():
        print(label, r["features"], "F1 %.4f FAR %.4f acc %.4f" % (r["check_macro_f1"], r["check_far"], r["check_accuracy"]))
    for group, v in results["augmented"]["grouped_permutation_importance"].items():
        print("  %-30s drop %.4f (sd %.4f)" % (group, v["mean_macro_f1_drop"], v["sd"]))
    print("gain %.4f -> %s" % (gain, decision))


if __name__ == "__main__":
    main()
