"""Deterministic relay_train analysis for T24 (development only; no model calls).

Reads relay_train through the same evidence tools the specialists use, joins the
training label on the scoring side, splits relays (monitored_node) into a fit half
and a check half, and reports per-class distributions of every rule-bearing
reference. Never run on validation or test partitions.
"""

import argparse
import hashlib
import json
import random
import statistics
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, iter_cases, member  # noqa: E402
from iov_diagnosis.decision import citation_index  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS  # noqa: E402

SPLIT = "relay_train"
LOCAL = "raw_sources.watchdog_direct_observation."
QUEUE = "raw_sources.node_or_neighbor_query.monitored_node_report."
LINKQ = "raw_sources.node_or_neighbor_query.reported_link_quality_window."
MOB = "raw_sources.protocol_message.advertised_mobility_window."
OTHER = "raw_sources.other_watchdog_query."


def scoring_side(archive):
    """Labels and relay grouping keys, read separately from the inference path."""
    labels, relays, cases = {}, {}, {}
    with zipfile.ZipFile(archive) as handle, handle.open(member(SPLIT)) as source:
        for line in source:
            row = json.loads(line)
            payload = json.loads(next(m for m in row["messages"] if m["role"] == "user")["content"])
            labels[row["sample_id"]] = row["ground_truth"]["true_behavior"]
            relays[row["sample_id"]] = payload["monitored_node"]
            cases[row["sample_id"]] = row["metadata"]["generation_case"]
    return labels, relays, cases


def features(case):
    views = {role: EVIDENCE_TOOLS[role](case) for role in EVIDENCE_TOOLS}
    idx = {role: citation_index(view) for role, view in views.items()}
    witness = idx["witness"]
    duration = witness.get("window.duration_s")
    neighbors = sorted({key.rsplit(".", 1)[0] for key in witness if "watchdog_reports[" in key})
    fresh = [p for p in neighbors if witness.get(p + ".report_age_s") is not None and witness[p + ".report_age_s"] <= duration]
    up, down = witness.get(OTHER + "upstream_sent_counter"), witness.get(OTHER + "downstream_received_counter")
    out = {
        "status": case.status,
        "coverage": {role: views[role]["coverage"]["fraction"] for role in views},
        "local_shortfall": witness.get(LOCAL + "observed_shortfall_fraction"),
        "counter_shortfall": (1 - down / up) if up and down is not None and up > 0 else None,
        "watchdog_rssi_mean": idx["link"].get(LOCAL + "watchdog_measured_rssi_from_node_dbm_samples#mean"),
        "upstream_rssi_mean": idx["link"].get(LINKQ + "upstream_to_monitored_rssi_dbm_samples#mean"),
        "downstream_rssi_mean": idx["link"].get(LINKQ + "monitored_to_downstream_rssi_dbm_samples#mean"),
        "queue_mean": idx["congestion"].get(QUEUE + "queue_occupancy_percent_samples#mean"),
        "queue_drop": idx["congestion"].get(QUEUE + "queue_drop_percent"),
        "delay_ms": idx["congestion"].get(LOCAL + "avg_forwarding_delay_ms"),
        "route_changes": idx["mobility"].get(LOCAL + "observed_route_change_count"),
        "speed_mean": idx["mobility"].get(MOB + "speed_samples_mps#mean"),
        "heading_change": idx["mobility"].get(MOB + "heading_samples_deg#observed_total_heading_change_deg"),
        "neighbor_reports": len(neighbors),
        "fresh_neighbor_reports": len(fresh),
        "neighbor_shortfalls": [witness.get(p + ".observed_shortfall_fraction") for p in fresh],
        "neighbor_rssi": [witness.get(p + ".avg_rssi_from_monitored_node_dbm") for p in fresh],
        "neighbor_ages": [witness.get(p + ".report_age_s") for p in neighbors],
    }
    rssi = [v for v in (out["watchdog_rssi_mean"], out["upstream_rssi_mean"], out["downstream_rssi_mean"]) if v is not None]
    out["min_link_rssi_mean"] = min(rssi) if rssi else None
    return out


def quantiles(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return {"n": 0}
    q = statistics.quantiles(values, n=20, method="inclusive") if len(values) > 1 else [values[0]] * 19
    return {"n": len(values), "min": values[0], "p05": q[0], "p25": q[4], "p50": q[9], "p75": q[14], "p95": q[18], "max": values[-1]}


def best_cut(rows, key, positive, direction, half):
    """Threshold maximising balanced accuracy for one positive class vs all other classes."""
    data = [(r[key], r["label"] in positive) for r in rows if r["half"] == half and r[key] is not None]
    values = sorted({v for v, _ in data})
    pos = sum(p for _, p in data)
    neg = len(data) - pos
    best = None
    for cut in values:
        if direction == ">=":
            tp = sum(p and v >= cut for v, p in data); fp = sum((not p) and v >= cut for v, p in data)
        else:
            tp = sum(p and v <= cut for v, p in data); fp = sum((not p) and v <= cut for v, p in data)
        bal = (tp / pos + (1 - fp / neg)) / 2 if pos and neg else 0
        if best is None or bal > best["balanced_accuracy"]:
            best = {"cut": cut, "balanced_accuracy": bal, "tpr": tp / pos if pos else None, "fpr": fp / neg if neg else None}
    return best


def evaluate_cut(rows, key, positive, direction, cut, half):
    data = [(r[key], r["label"] in positive) for r in rows if r["half"] == half and r[key] is not None]
    pos = sum(p for _, p in data); neg = len(data) - pos
    hit = (lambda v: v >= cut) if direction == ">=" else (lambda v: v <= cut)
    tp = sum(p and hit(v) for v, p in data); fp = sum((not p) and hit(v) for v, p in data)
    return {"tpr": tp / pos if pos else None, "fpr": fp / neg if neg else None,
            "balanced_accuracy": (tp / pos + 1 - fp / neg) / 2 if pos and neg else None, "n": len(data)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=630)
    args = parser.parse_args()
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise SystemExit("Output directory must be new or empty")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    labels, relays, generation = scoring_side(args.archive)
    relay_ids = sorted(set(relays.values()))
    random.Random(args.seed).shuffle(relay_ids)
    fit_relays = set(relay_ids[: len(relay_ids) // 2])

    rows = []
    for case in iter_cases(args.archive, SPLIT):
        row = features(case)
        row.update(case_id=case.case_id, label=labels[case.case_id], generation_case=generation[case.case_id],
                   half="fit" if relays[case.case_id] in fit_relays else "check")
        rows.append(row)

    classes = sorted(set(labels.values()))
    scalar = ["local_shortfall", "counter_shortfall", "watchdog_rssi_mean", "upstream_rssi_mean", "downstream_rssi_mean",
              "min_link_rssi_mean", "queue_mean", "queue_drop", "delay_ms", "route_changes", "speed_mean", "heading_change",
              "neighbor_reports", "fresh_neighbor_reports"]
    by_class = {}
    for label in classes:
        subset = [r for r in rows if r["label"] == label]
        entry = {"n": len(subset), "status": dict(Counter(r["status"] for r in subset))}
        for key in scalar:
            entry[key] = quantiles(r[key] for r in subset)
            entry[key]["missing"] = sum(r[key] is None for r in subset)
        entry["neighbor_shortfall_each"] = quantiles(v for r in subset for v in r["neighbor_shortfalls"])
        entry["neighbor_rssi_each"] = quantiles(v for r in subset for v in r["neighbor_rssi"])
        entry["neighbor_age_each"] = quantiles(v for r in subset for v in r["neighbor_ages"])
        entry["coverage_mean"] = {role: statistics.mean(r["coverage"][role] for r in subset) for role in ("link", "congestion", "mobility", "witness")}
        entry["coverage_below_1"] = {role: sum(r["coverage"][role] < 1 for r in subset) for role in ("link", "congestion", "mobility", "witness")}
        by_class[label] = entry

    # Rule-table candidates: each rule's own cause vs every other class, chosen on the fit half, checked on the other.
    benign_targets = {"link": {"honest_link_degradation"}, "congestion": {"honest_congestion_full_queue"}}
    malicious = {"malicious_blackhole", "malicious_selective_forwarding"}
    rules = [("min_link_rssi_mean", benign_targets["link"], "<="), ("watchdog_rssi_mean", benign_targets["link"], "<="),
             ("upstream_rssi_mean", benign_targets["link"], "<="), ("downstream_rssi_mean", benign_targets["link"], "<="),
             ("queue_mean", benign_targets["congestion"], ">="), ("queue_drop", benign_targets["congestion"], ">="),
             ("delay_ms", benign_targets["congestion"], ">="),
             ("route_changes", malicious, ">="), ("speed_mean", malicious, ">="), ("heading_change", malicious, ">="),
             ("local_shortfall", malicious, ">="), ("counter_shortfall", malicious, ">=")]
    cuts = []
    for key, positive, direction in rules:
        best = best_cut(rows, key, positive, direction, "fit")
        cuts.append({"feature": key, "positive": sorted(positive), "direction": direction, "fit": best,
                     "check": evaluate_cut(rows, key, positive, direction, best["cut"], "check") if best else None})

    hard = {}
    for gc in sorted(set(generation.values())):
        subset = [r for r in rows if r["generation_case"] == gc]
        hard[gc] = {"label": Counter(r["label"] for r in subset).most_common(1)[0][0], "n": len(subset),
                    "local_shortfall_p50": quantiles(r["local_shortfall"] for r in subset).get("p50"),
                    "fresh_neighbor_reports_mean": statistics.mean(r["fresh_neighbor_reports"] for r in subset),
                    "queue_mean_p50": quantiles(r["queue_mean"] for r in subset).get("p50"),
                    "min_link_rssi_p50": quantiles(r["min_link_rssi_mean"] for r in subset).get("p50"),
                    "status": dict(Counter(r["status"] for r in subset))}

    summary = {"split": SPLIT, "cases": len(rows), "relays": len(relay_ids), "fit_relays": len(fit_relays),
               "fit_cases": sum(r["half"] == "fit" for r in rows), "check_cases": sum(r["half"] == "check" for r in rows),
               "seed": args.seed, "by_class": by_class, "single_rule_cuts": cuts, "by_generation_case_development_only": hard,
               "note": "Development analysis on relay_train only. Labels used for analysis as SPLIT_PROTOCOL.md permits; nothing here enters the inference path."}
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    halves = {r["case_id"]: r["half"] for r in rows}
    (args.output_dir / "relay_halves.json").write_text(json.dumps({"fit_relays": sorted(fit_relays), "case_half": halves}, indent=0) + "\n", encoding="utf-8")
    with (args.output_dir / "features.jsonl").open("w", encoding="utf-8") as handle:
        for r in rows:
            handle.write(json.dumps(r) + "\n")
    print(json.dumps({"cases": len(rows), "fit_cases": summary["fit_cases"], "check_cases": summary["check_cases"],
                      "features_sha256": hashlib.sha256((args.output_dir / "features.jsonl").read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()
