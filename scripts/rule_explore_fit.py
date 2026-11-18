"""T29 exploration of accusation-rule forms on the relay_train FIT half only (design data; the check half is not read).

Part A counts deterministic witness-gate passes per label for hand-written variants. A gate pass is not an
accusation: the arbiter also needs verified malicious support (a witness citation >= witness_shortfall) and no
leading benign cause, and the congestion specialist cleared every congestion gate pass in validation pass 1.
Part B bounds what an interpretable rule could add inside the ambiguous band (current gate fails, some fresh
visible monitor or the local watchdog sees shortfall >= 0.4): depth-2 and depth-3 trees, out-of-fold over
relay-grouped 5-fold splits within the fit half. Relay IDs and labels are read on the scoring side only.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.model_selection import GroupKFold
from sklearn.tree import DecisionTreeClassifier, export_text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import citation_index, load_policy, supports_cause, witness_gate  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS  # noqa: E402
from train_analysis import scoring_side  # noqa: E402

P = "raw_sources."
RAW = {
    "queue_drop_claim": P + "node_or_neighbor_query.monitored_node_report.queue_drop_percent",
    "queue_occupancy_claim": P + "node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean",
    "delay_watchdog": P + "watchdog_direct_observation.avg_forwarding_delay_ms",
    "heading_change_advertised": P + "protocol_message.advertised_mobility_window.heading_samples_deg#observed_total_heading_change_deg",
    "speed_advertised": P + "protocol_message.advertised_mobility_window.speed_samples_mps#mean",
    "route_changes_watchdog": P + "watchdog_direct_observation.observed_route_change_count",
    "rssi_W": P + "watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean",
    "rssi_U": P + "node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples#mean",
    "rssi_D": P + "node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples#mean",
}
UP, DOWN = P + "other_watchdog_query.upstream_sent_counter", P + "other_watchdog_query.downstream_received_counter"


def window(case, policy):
    gate = witness_gate(case, policy)
    checks = gate["monitor_checks"]
    ids = Counter(c["monitor"] for c in checks)
    index = {}
    for role in EVIDENCE_TOOLS:
        index.update(citation_index(EVIDENCE_TOOLS[role](case)))
    duration = index.get("window.duration_s")
    visible = sorted(c["shortfall"] for c in checks
                     if ids[c["monitor"]] == 1 and None not in (c["shortfall"], c["rssi"], c["age"])
                     and duration is not None and c["age"] <= duration and c["rssi"] >= policy["monitor_min_rssi_dbm"])
    benign = {}
    for role in ("link", "congestion", "mobility"):
        view = citation_index(EVIDENCE_TOOLS[role](case))
        benign[role] = any(supports_cause(r, v, role, policy) for r, v in view.items() if supports_cause(r, v, role, policy) is not None)
    up, down = index.get(UP), index.get(DOWN)
    row = {"gate": gate["passed"], "visible": visible, "benign": benign,
           "local": index.get(P + "watchdog_direct_observation.observed_shortfall_fraction"),
           "counter": 1 - down / up if up and down is not None else None}
    row.update({k: index.get(v) for k, v in RAW.items()})
    return row


def part_a(rows, labels):
    names = sorted(set(labels.values()))
    total = Counter(labels[c] for c in rows)
    out = {}

    def add(name, test):
        passed = Counter(labels[c] for c, r in rows.items() if test(r))
        out[name] = {lab: f"{passed[lab]}/{total[lab]}" for lab in names}

    add("current gate", lambda r: r["gate"])
    for s in (0.4, 0.45, 0.5, 0.55):
        for k in (1, 2):
            for counter in (True, False):
                def partial(r, s=s, k=k, counter=counter):
                    ok = sum(v >= s for v in r["visible"]) >= k and not any(v < s - 0.2 for v in r["visible"])
                    if counter:
                        ok = ok and r["counter"] is not None and r["counter"] >= s
                    return ok and not any(r["benign"].values())
                add(f"current gate OR ({k} visible >= {s}{' & counter >= ' + str(s) if counter else ''} & no benign rule holds)",
                    lambda r, partial=partial: r["gate"] or partial(r))
    return out


def part_b(rows, labels, relays):
    band = [c for c, r in sorted(rows.items()) if not r["gate"] and (max(r["visible"], default=0) >= 0.4 or (r["local"] or 0) >= 0.4)]
    feats = ["max_visible", "min_visible", "n_visible", "local", "counter"] + list(RAW)

    def vec(r):
        v = {"max_visible": max(r["visible"], default=np.nan), "min_visible": min(r["visible"], default=np.nan),
             "n_visible": len(r["visible"]), "local": r["local"], "counter": r["counter"], **{k: r[k] for k in RAW}}
        return [np.nan if v[f] is None else float(v[f]) for f in feats]

    x = np.asarray([vec(rows[c]) for c in band])
    x = np.where(np.isnan(x), -999.0, x)  # explicit missing marker for the tree
    lab = np.asarray([labels[c] for c in band])
    y = np.char.startswith(lab.astype(str), "malicious")
    groups = np.asarray([relays[c] for c in band])
    out = {"band_windows": dict(Counter(lab)), "features": feats, "trees": {}}
    for depth in (2, 3):
        prob = np.zeros(len(band))
        for train, test in GroupKFold(n_splits=5).split(x, y, groups):
            tree = DecisionTreeClassifier(max_depth=depth, min_samples_leaf=20, random_state=630).fit(x[train], y[train])
            prob[test] = tree.predict_proba(x[test])[:, list(tree.classes_).index(True)]
        cut_rows = {}
        for cut in (0.6, 0.7, 0.8, 0.9):
            flagged = Counter(lab[prob >= cut])
            cut_rows[str(cut)] = dict(sorted(flagged.items()))
        full = DecisionTreeClassifier(max_depth=depth, min_samples_leaf=20, random_state=630).fit(x, y)
        out["trees"][f"depth_{depth}"] = {"out_of_fold_flagged_by_leaf_malicious_fraction": cut_rows,
                                          "tree_on_whole_band": export_text(full, feature_names=feats, decimals=2)}
    return out


def part_c(rows, labels):
    """Explicit forms of the depth-3 tree path, as gate-only additions to the current gate (fit half)."""
    names = sorted(set(labels.values()))
    total = Counter(labels[c] for c in rows)
    out = {}
    for strong in (0.6, 0.65):
        for drop in (30, 40, 50):
            for heading in (60, 75, 90):
                for no_contra in (False, True):
                    def extra(r, strong=strong, drop=drop, heading=heading, no_contra=no_contra):
                        if r["queue_drop_claim"] is None or r["heading_change_advertised"] is None:
                            return False
                        ok = max(r["visible"], default=0) >= strong and r["queue_drop_claim"] <= drop and r["heading_change_advertised"] <= heading
                        if no_contra:
                            ok = ok and not any(v < 0.4 for v in r["visible"])
                        return ok
                    passed = Counter(labels[c] for c, r in rows.items() if r["gate"] or extra(r))
                    out[f"gate OR (visible >= {strong} & queue_drop_claim <= {drop} & heading_advertised <= {heading}{' & no visible < 0.4' if no_contra else ''})"] = {
                        lab: f"{passed[lab]}/{total[lab]}" for lab in names}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/rule_candidates/explore_fit/report.json")
    args = parser.parse_args()
    policy = load_policy(ROOT / "configs/decision_policy.json")
    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    labels, relays, _ = scoring_side(DEFAULT_ARCHIVE)
    rows = {c.case_id: window(c, policy) for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)
            if halves[c.case_id] == "fit" and c.status != "invalid_input"}
    report = {"split": "relay_train fit half only", "windows": len(rows),
              "part_a_gate_passes_not_accusations": part_a(rows, labels), "part_b_rule_form_ceiling": part_b(rows, labels, relays),
              "part_c_explicit_tree_path_gate_passes": part_c(rows, labels)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for name, row in report["part_a_gate_passes_not_accusations"].items():
        print(f"{name:95s}", " ".join(f"{k[:10]}={v}" for k, v in row.items()))
    b = report["part_b_rule_form_ceiling"]
    print("band", b["band_windows"])
    for depth, t in b["trees"].items():
        print(depth, json.dumps(t["out_of_fold_flagged_by_leaf_malicious_fraction"]))
        print(t["tree_on_whole_band"])
    for name, row in report["part_c_explicit_tree_path_gate_passes"].items():
        print(f"{name:95s}", " ".join(f"{k[:10]}={v}" for k, v in row.items()))


if __name__ == "__main__":
    main()
