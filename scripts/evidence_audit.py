"""T27 evidence and rule audit (declared in artifacts/dev/evidence_audit/declaration.json before it ran).

Descriptive only: separates evidence and rule limits that no model output can overcome from steps that depend
on the model's reading, for selective forwarding and honest link degradation. Changes nothing. Refuses every
split except relay_train and relay_validation; the relay_validation parts are validation-informed analysis under
SPLIT_PROTOCOL.md Amendment 1.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, VALIDATION_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import (arbitrate, citation_index, load_policy, rule_checks, triage,  # noqa: E402
                                    witness_gate)
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import FEATURES, derived_features, extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.select_policy import load_traces  # noqa: E402

ALLOWED = (TRAIN_SPLIT, VALIDATION_SPLIT)
BENIGN_ROLES = ("link", "congestion", "mobility")
FOCUS = ("malicious_selective_forwarding", "honest_link_degradation")
TARGET = {"malicious_selective_forwarding": ("malicious", "witness"), "honest_link_degradation": ("benign", "link")}
LINK_RSSI = ("monitored_to_downstream_rssi_dbm_samples#mean", "upstream_to_monitored_rssi_dbm_samples#mean",
             "watchdog_measured_rssi_from_node_dbm_samples#mean")


def checked_split(split):
    if split not in ALLOWED:
        raise SystemExit(f"Refusing split {split}: this audit reads relay_train and relay_validation only")
    return split


def gate_breakdown(gate, policy, duration):
    reasons = Counter()
    qualifying = {m["monitor"] for m in gate["qualifying_monitors"]}
    monitors = Counter(c["monitor"] for c in gate.get("monitor_checks", []))
    for c in gate.get("monitor_checks", []):
        if c["monitor"] in qualifying:
            continue
        if monitors[c["monitor"]] > 1:
            reasons["duplicate_monitor_id"] += 1
        elif c["shortfall"] is None or c["rssi"] is None or c["age"] is None:
            reasons["missing_value"] += 1
        elif duration is None or c["age"] > duration:
            reasons["stale_or_unknown_age"] += 1
        elif c["rssi"] < policy["monitor_min_rssi_dbm"]:
            reasons["rssi_below_visibility"] += 1
        elif c["shortfall"] < policy["gate_witness_shortfall"]:
            reasons["shortfall_below_confirmation"] += 1
        else:
            reasons["other"] += 1
    n = len(gate["qualifying_monitors"])
    if gate["passed"]:
        outcome = "passed"
    elif gate.get("contradictory_reliable_reports"):
        outcome = "contradiction" if n >= 2 else "contradiction_and_fewer_than_two"
    elif n < 2:
        outcome = f"{n}_qualifying_monitor" + ("s" if n != 1 else "")
    else:
        outcome = "spread_above_limit"
    return outcome, n, dict(reasons)


def deterministic(case, policy):
    if case.status == "invalid_input":
        return {"status": "invalid_input"}
    row = {"status": case.status, "triaged": triage(case, policy)["closed"], "coverage": {}, "rules": {}}
    for role in CAUSE_BY_ROLE:
        view = EVIDENCE_TOOLS[role](case)
        checks = rule_checks(view, role, policy)
        usable = [c for c in checks if c["available"] and c.get("verifiable", True)]
        row["coverage"][role] = view["coverage"]["fraction"]
        row["rules"][role] = {"available": sum(c["available"] for c in checks), "usable": len(usable),
                              "holds": sum(c["holds"] for c in usable), "against": sum(not c["holds"] for c in usable)}
        if role == "witness":
            duration = citation_index(view).get("window.duration_s")
        if role == "link":
            index = citation_index(view)
            row["link_rssi"] = {s.split("_samples")[0]: next((v for k, v in index.items() if k.endswith(s)), None) for s in LINK_RSSI}
    cov, rules = row["coverage"], row["rules"]
    row["benign_reachable_by_role"] = {r: rules[r]["holds"] > 0 and cov[r] >= policy["theta_benign"] for r in BENIGN_ROLES}
    row["benign_reachable"] = any(row["benign_reachable_by_role"].values())
    conditions = {
        "witness_supporting_rule": rules["witness"]["holds"] > 0,
        "witness_coverage_ge_theta_high": cov["witness"] >= policy["theta_high"],
        "benign_roles_assessable": all(rules[r]["usable"] > 0 and cov[r] >= policy["kappa_min"] for r in BENIGN_ROLES),
        "mean_coverage_ge_K_min": sum(cov.values()) / len(cov) >= policy["K_min"],
    }
    gate = witness_gate(case, policy)
    outcome, n, reasons = gate_breakdown(gate, policy, duration)
    row["malicious_conditions"] = conditions
    row["malicious_reachable_without_gate"] = all(conditions.values())
    row["gate"] = {"passed": gate["passed"], "outcome": outcome, "qualifying": n, "non_qualifying_reasons": reasons}
    row["malicious_reachable"] = row["malicious_reachable_without_gate"] and gate["passed"]
    d = derived_features(case)
    row["shortfall"] = {"local": d[0], "counter": d[1], "neighbor_mean": d[2], "fresh_neighbors": d[5]}
    return row


def quantiles(values):
    values = [v for v in values if v is not None and not (isinstance(v, float) and np.isnan(v))]
    if not values:
        return {"n": 0}
    q = np.percentile(values, [10, 25, 50, 75, 90])
    return {"n": len(values), **{f"p{p}": round(float(v), 4) for p, v in zip((10, 25, 50, 75, 90), q)}}


def summarise_deterministic(rows, truth):
    by_label = defaultdict(list)
    for cid, row in rows.items():
        by_label[truth[cid]["detailed_label"]].append(row)
    out = {}
    for label, items in sorted(by_label.items()):
        valid = [r for r in items if r["status"] != "invalid_input"]
        live = [r for r in valid if not r["triaged"]]
        s = {"windows": len(items), "invalid_input": len(items) - len(valid), "triaged": len(valid) - len(live),
             "not_triaged": len(live)}
        if live:
            s["benign_reachable"] = sum(r["benign_reachable"] for r in live)
            s["benign_reachable_by_role"] = {role: sum(r["benign_reachable_by_role"][role] for r in live) for role in BENIGN_ROLES}
            s["role_has_supporting_rule"] = {role: sum(r["rules"][role]["holds"] > 0 for r in live) for role in CAUSE_BY_ROLE}
            s["role_has_no_usable_rule"] = {role: sum(r["rules"][role]["usable"] == 0 for r in live) for role in CAUSE_BY_ROLE}
            s["malicious_conditions_failing"] = {k: sum(not r["malicious_conditions"][k] for r in live) for k in live[0]["malicious_conditions"]}
            s["malicious_reachable_without_gate"] = sum(r["malicious_reachable_without_gate"] for r in live)
            s["gate_passed"] = sum(r["gate"]["passed"] for r in live)
            s["malicious_reachable"] = sum(r["malicious_reachable"] for r in live)
            s["gate_outcome"] = dict(Counter(r["gate"]["outcome"] for r in live).most_common())
            reasons = Counter()
            for r in live:
                reasons.update(r["gate"]["non_qualifying_reasons"])
            s["gate_non_qualifying_monitor_reasons"] = dict(reasons.most_common())
            s["coverage_quantiles"] = {role: quantiles([r["coverage"][role] for r in live]) for role in CAUSE_BY_ROLE}
        s["distributions"] = {
            "local_shortfall": quantiles([r["shortfall"]["local"] for r in valid]),
            "counter_shortfall": quantiles([r["shortfall"]["counter"] for r in valid]),
            "neighbor_shortfall_mean": quantiles([r["shortfall"]["neighbor_mean"] for r in valid]),
            "fresh_neighbor_reports": quantiles([r["shortfall"]["fresh_neighbors"] for r in valid]),
            **{"link_rssi::" + k: quantiles([r["link_rssi"][k] for r in valid]) for k in (valid[0]["link_rssi"] if valid else {})}}
        out[label] = s
    return out


def first_failing_step(label, record, trace, det, policy, case):
    target, role = TARGET[label]
    if record["diagnosis"] == target:
        return "correct", None
    decision = trace.get("decision") or {}
    if decision.get("triaged"):
        return "triaged", None
    if record["execution_status"] != "completed":
        return "execution_failure", record["execution_status"]
    if label == "honest_link_degradation" and not det["benign_reachable"]:
        return "unreachable_deterministic", "no benign role has a supporting rule with coverage >= theta_benign"
    if label == "malicious_selective_forwarding" and not det["malicious_reachable_without_gate"]:
        return "unreachable_deterministic", ",".join(k for k, v in det["malicious_conditions"].items() if not v)
    v = trace["verified_reports"][role]
    if not v["assessed"]:
        if v.get("error"):
            return "target_role_not_assessed", "invalid_report"
        if not v.get("coverage_matches", False):
            return "target_role_not_assessed", "coverage_mismatch"
        if not v["checks"]:
            return "target_role_not_assessed", "no_citations"
        direction = "supports" if v["score"] >= 0.5 else "opposes"
        if not any(c["stance"] == direction for c in v["passed_citations"]):
            failed = [c for c in v["checks"] if not c["passed"]]
            if failed:
                kinds = Counter("missing_field" if not c["exists_in_own_view"] else "value" if not c["value_match"]
                                else "stale" if c["stale_or_unknown_age"] else "direction" for c in failed)
                return "target_role_not_assessed", "citations_failed:" + "+".join(sorted(kinds))
            return "target_role_not_assessed", "no_verified_citation_in_conclusion_direction"
        return "target_role_not_assessed", "abstained"
    if v["score"] < 0.5:
        holds, against = det["rules"][role]["holds"], det["rules"][role]["against"]
        # Declared: "against" only when the role's checks hold for its cause; mixed checks count as consistent.
        if holds > 0 and against == 0:
            return "target_role_reading_against_rules", f"holds {holds} / against {against}"
        return "target_role_reading_consistent_with_rules", f"holds {holds} / against {against}"
    gate = witness_gate(case, policy)
    arb = arbitrate(trace["verified_reports"], gate, policy)
    support = arb["cause_support"][CAUSE_BY_ROLE[role]]
    threshold = policy["theta_high"] if role == "witness" else policy["theta_benign"]
    if support < threshold or arb["K"] < policy["K_min"]:
        return "aggregation_below_threshold", f"support {support:.3f} vs {threshold}, K {arb['K']:.3f}"
    if label == "honest_link_degradation":
        return "competing_cause", arb["diagnosis"]
    leading = max(arb["cause_support"][r] for r in BENIGN_ROLES)
    if leading >= policy["theta_benign"]:
        return "competing_cause", f"leading benign {leading:.3f}"
    if not arb["benign_causes_assessed"]:
        return "benign_roles_not_assessed", None
    if not gate["passed"]:
        return "gate", det["gate"]["outcome"]
    return "unexplained", None


def trace_layer(run_dir, split, cases, truth, dets, policy):
    _, traces = load_traces(run_dir, "collaborative")
    mismatches = []
    for cid, (record, trace) in traces.items():
        if record["execution_status"] != "completed" or (trace.get("decision") or {}).get("triaged"):
            continue
        replayed = arbitrate(trace["verified_reports"], witness_gate(cases[cid], policy), policy)["diagnosis"]
        if replayed != record["diagnosis"]:
            mismatches.append(cid)
    gate_vs_diagnosis = Counter()
    for cid, (record, trace) in traces.items():
        if record["execution_status"] == "completed" and not (trace.get("decision") or {}).get("triaged"):
            gate_vs_diagnosis["%s | %s | %s" % (truth[cid]["detailed_label"], "gate_passed" if dets[cid]["gate"]["passed"] else "gate_failed",
                                                record["diagnosis"])] += 1
    out = {"run_id": json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))["run_id"],
           "split": split, "replay_mismatches": mismatches,
           "gate_vs_diagnosis_untriaged (added after the declaration, 19 Nov)": dict(sorted(gate_vs_diagnosis.items()))}
    for label in FOCUS:
        steps, details, per_case = Counter(), defaultdict(Counter), {}
        for cid, (record, trace) in traces.items():
            if truth[cid]["detailed_label"] != label:
                continue
            step, detail = first_failing_step(label, record, trace, dets[cid], policy, cases[cid])
            steps[step] += 1
            if detail is not None and not detail.startswith(("support ", "holds ", "leading ")):
                details[step][detail] += 1
            per_case[cid] = {"step": step, "detail": detail, "diagnosis": record["diagnosis"]}
        out[label] = {"windows": sum(steps.values()), "first_failing_step": dict(steps.most_common()),
                      "detail": {k: dict(v.most_common()) for k, v in details.items()}, "cases": per_case}
    return out


GROUPS = {
    "rssi_series": lambda n: "rssi" in n and "watchdog_reports" not in n,
    "queue_and_drop": lambda n: "queue" in n,
    "forwarding_delay": lambda n: "delay" in n,
    "mobility": lambda n: any(k in n for k in ("speed", "heading", "route_change")),
    "local_counts": lambda n: "watchdog_direct_observation.packets" in n,
    "upstream_downstream_counters": lambda n: "_counter" in n,
    "neighbor_reports": lambda n: "watchdog_reports" in n,
    "derived_local_shortfall": lambda n: n == "derived::local_shortfall",
    "derived_counter_shortfall": lambda n: n == "derived::counter_shortfall",
    "derived_neighbor_shortfall": lambda n: n.startswith("derived::neighbor") or n == "derived::fresh_neighbor_reports",
    "window_duration": lambda n: "duration" in n,
}


def b2_layer(cases, truth, halves):
    rows = [(c, extract_features(c)) for c in cases if c.status != "invalid_input"]
    x = np.vstack([f for _, f in rows])
    y = np.asarray([truth[c.case_id]["diagnosis"] for c, _ in rows])
    label = np.asarray([truth[c.case_id]["detailed_label"] for c, _ in rows])
    fit = np.asarray([halves[c.case_id] == "fit" for c, _ in rows])
    names = [f["name"] for f in FEATURES]
    pair = fit & np.isin(label, FOCUS)
    auc = {}
    for i, name in enumerate(names):
        col, is_sf = x[pair, i], label[pair] == FOCUS[0]
        ok = ~np.isnan(col)
        if ok.sum() < 20 or len(set(is_sf[ok])) < 2 or np.nanstd(col) == 0:
            continue
        a = roc_auc_score(is_sf[ok], col[ok])
        auc[name] = {"auc_sf_vs_link": round(float(a), 4), "separation": round(float(max(a, 1 - a)), 4),
                     "higher_in": FOCUS[0] if a >= 0.5 else FOCUS[1], "available_fraction": round(float(ok.mean()), 4)}
    auc = dict(sorted(auc.items(), key=lambda kv: -kv[1]["separation"]))
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    model = make_model(params).fit(x[fit], y[fit])
    check = ~fit & np.isin(label, FOCUS)
    xs, ys = x[check], y[check]
    pred = model.predict(xs)
    outcomes = {lab: dict(Counter(pred[label[check] == lab])) for lab in FOCUS}
    base = float((pred == ys).mean())
    rng = np.random.default_rng(630)
    importance = {}
    for group, test in GROUPS.items():
        idx = [i for i, n in enumerate(names) if test(n)]
        drops = []
        for _ in range(10):
            shuffled = xs.copy()
            shuffled[:, idx] = shuffled[rng.permutation(len(xs))][:, idx]
            drops.append(base - float((model.predict(shuffled) == ys).mean()))
        importance[group] = {"mean_accuracy_drop": round(float(np.mean(drops)), 4), "sd": round(float(np.std(drops)), 4), "columns": len(idx)}
    return {"fit_pair_windows": int(pair.sum()), "check_pair_windows": int(check.sum()),
            "univariate_auc_top20": dict(list(auc.items())[:20]),
            "check_half_outcomes": outcomes, "check_pair_accuracy": round(base, 4),
            "two_class_grouped_permutation_importance": dict(sorted(importance.items(), key=lambda kv: -kv[1]["mean_accuracy_drop"]))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/dev/evidence_audit")
    parser.add_argument("--validation-run", type=Path, default=ROOT / "artifacts/local/runs/relay_validation_gpu")
    parser.add_argument("--train-run", type=Path, default=ROOT / "artifacts/local/runs/compare_b15_B")
    parser.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    args = parser.parse_args()
    policy = load_policy(ROOT / "configs/decision_policy.json")
    selected = load_policy(ROOT / "artifacts/validation/policy_selection/selected_policy.json")
    report = {"declaration": "artifacts/dev/evidence_audit/declaration.json", "policy": "configs/decision_policy.json"}
    per_case = {}
    for split, run in ((TRAIN_SPLIT, args.train_run), (VALIDATION_SPLIT, args.validation_run)):
        checked_split(split)
        cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, split)}
        truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, split)}
        dets = {cid: deterministic(c, policy) for cid, c in cases.items()}
        sel = {cid: deterministic(c, selected) for cid, c in cases.items()}
        report[split] = {"deterministic": summarise_deterministic(dets, truth),
                         "deterministic_selected_policy": {label: {k: s.get(k) for k in ("not_triaged", "benign_reachable", "malicious_reachable_without_gate", "gate_passed", "malicious_reachable")}
                                                           for label, s in summarise_deterministic(sel, truth).items()},
                         "trace": trace_layer(run, split, cases, truth, dets, policy)}
        per_case[split] = report[split]["trace"]
        if split == TRAIN_SPLIT:
            halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
            report["b2_relay_train"] = b2_layer(list(cases.values()), truth, halves)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    cases_out = {split: {label: per_case[split][label].pop("cases") for label in FOCUS} for split in per_case}
    (args.output_dir / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    (args.output_dir / "trace_cases.json").write_text(json.dumps(cases_out, indent=1) + "\n", encoding="utf-8")
    for split in (TRAIN_SPLIT, VALIDATION_SPLIT):
        t = report[split]["trace"]
        print(split, t["run_id"], "replay mismatches", len(t["replay_mismatches"]))
        for label in FOCUS:
            d = report[split]["deterministic"][label]
            print(" ", label, "windows", d["windows"], "not triaged", d.get("not_triaged"), "benign reachable", d.get("benign_reachable"),
                  "mal reachable w/o gate", d.get("malicious_reachable_without_gate"), "gate passed", d.get("gate_passed"))
            print("    trace", t[label]["windows"], t[label]["first_failing_step"])


if __name__ == "__main__":
    main()
