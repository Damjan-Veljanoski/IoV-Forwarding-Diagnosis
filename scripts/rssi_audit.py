"""T29 RSSI measurement audit on relay_train (declared in artifacts/dev/rssi_audit/declaration.json). Descriptive."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.random_forest import FEATURES, extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

P = "raw_sources."
COLUMNS = {
    "W_mean": P + "watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples::mean",
    "W_min": P + "watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples::min",
    "U_mean": P + "node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples::mean",
    "U_min": P + "node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples::min",
    "D_mean": P + "node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples::mean",
    "D_min": P + "node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples::min",
    "N_mean": P + "other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::mean",
    "N_min": P + "other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::min",
    "local": "derived::local_shortfall",
    "counter": "derived::counter_shortfall",
    "neighbor": "derived::neighbor_shortfall_mean",
}
LD = "honest_link_degradation"


def median(values):
    values = [v for v in values if not np.isnan(v)]
    return {"n": len(values), "median": round(float(np.median(values)), 4) if values else None}


def bucket(v, edges=(-80, -70)):
    if np.isnan(v):
        return "missing"
    return f"<= {edges[0]}" if v <= edges[0] else f"{edges[0]} to {edges[1]}" if v <= edges[1] else f"> {edges[1]}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/rssi_audit/report.json")
    args = parser.parse_args()
    truth = {t["case_id"]: t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    names = [f["name"] for f in FEATURES]
    idx = {k: names.index(v) for k, v in COLUMNS.items()}
    rows, labels, invalid = [], [], 0
    for case in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT):
        if case.status == "invalid_input":
            invalid += 1
            continue
        x = extract_features(case)
        rows.append({k: float(x[i]) for k, i in idx.items()})
        labels.append(truth[case.case_id])
    labels = np.asarray(labels)
    col = {k: np.asarray([r[k] for r in rows]) for k in COLUMNS}
    report = {"split": TRAIN_SPLIT, "windows": len(rows), "invalid_input_excluded": invalid, "columns": COLUMNS}

    q1 = {}
    for cut in (-75, -80, -85):
        table = defaultdict(Counter)
        for i, lab in enumerate(labels):
            pattern = "".join(k[0] if col[k][i] <= cut else "-" for k in ("W_mean", "U_mean", "D_mean"))
            table[lab][pattern] += 1
        q1[str(cut)] = {lab: dict(sorted(c.items())) for lab, c in sorted(table.items())}
    report["Q1_weak_patterns_WUD"] = q1

    q2 = {}
    for k in ("W_mean", "W_min", "U_mean", "U_min", "D_mean", "D_min", "N_mean", "N_min"):
        q2[k] = {}
        for other in sorted(set(labels) - {LD}):
            mask = np.isin(labels, (LD, other)) & ~np.isnan(col[k])
            a = roc_auc_score(labels[mask] == LD, -col[k][mask])  # weaker (more negative) RSSI scores higher for LD
            q2[k][other] = round(float(a), 4)
    report["Q2_auc_link_degradation_vs_label (weaker RSSI ranks link degradation higher)"] = q2

    q3, q4 = {}, {}
    for lab in sorted(set(labels)):
        m = labels == lab
        q3[lab] = {"local_minus_counter_by_W": {b: median((col["local"] - col["counter"])[m & (np.vectorize(bucket)(col["W_mean"]) == b)])
                                               for b in ("<= -80", "-80 to -70", "> -70")},
                   "neighbor_minus_counter_by_N": {b: median((col["neighbor"] - col["counter"])[m & (np.vectorize(bucket)(col["N_mean"]) == b)])
                                                  for b in ("<= -80", "-80 to -70", "> -70")}}
        q4[lab] = {b: {"counter": median(col["counter"][m & (np.vectorize(bucket)(col["D_mean"]) == b)]),
                       "local": median(col["local"][m & (np.vectorize(bucket)(col["D_mean"]) == b)])}
                   for b in ("<= -80", "-80 to -70", "> -70")}
    report["Q3_visibility_gap"] = q3
    report["Q4_forwarding_link"] = q4
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k.startswith("Q")}, indent=1))


if __name__ == "__main__":
    main()
