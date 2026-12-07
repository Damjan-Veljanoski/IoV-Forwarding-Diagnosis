"""T30 cross-fitted hybrid experiment on relay_train (declared in artifacts/dev/hybrid/declaration.json).

C0: B2 fitted on fit-half relays, predicting the 300 check-half windows. C1: a fixed logistic-regression selector
on B2's cross-fitted probabilities plus deterministic rule-layer features. C2: C1 plus agent-derived features from
the saved collaborative traces. Selectors are scored out of fold with relay-grouped 5-fold splits. Labels and
relay IDs are read on the scoring side only.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evidence_audit import deterministic  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, witness_gate  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.select_policy import load_traces  # noqa: E402
from train_analysis import scoring_side  # noqa: E402

LABELS = ["benign", "malicious", "insufficient_evidence"]
ROLES = ("link", "congestion", "mobility", "witness")
CAUSES = ("link", "congestion", "mobility", "malicious")


def rule_features(case, policy):
    d = deterministic(case, policy)
    gate = witness_gate(case, policy)
    checks = gate.get("monitor_checks", [])
    ids = Counter(c["monitor"] for c in checks)
    duration = case_duration(case)
    fresh = [c for c in checks if ids[c["monitor"]] == 1 and None not in (c["shortfall"], c["rssi"], c["age"])
             and c["rssi"] >= policy["monitor_min_rssi_dbm"] and c["age"] <= duration]
    return [float(d["triaged"]), float(gate["passed"]), float(d["rules"]["witness"]["holds"] > 0), float(d["benign_reachable"]),
            float(len(fresh)), float(max((c["shortfall"] for c in fresh), default=0.0))]


def case_duration(case):
    from iov_diagnosis.decision import citation_index
    from iov_diagnosis.evidence import EVIDENCE_TOOLS
    return citation_index(EVIDENCE_TOOLS["witness"](case)).get("window.duration_s", 0)


def agent_features(trace):
    decision = trace.get("decision") or {}
    if decision.get("triaged"):
        return [0.0] * 19  # 4 supports, K, benign assessed, 4 x (assessed, score), 3 diagnosis, debate, corrections
    support = decision.get("cause_support") or {}
    verified = trace.get("verified_reports") or {}
    row = [float(support.get(c, 0.0)) for c in CAUSES] + [float(decision.get("K") or 0.0), float(bool(decision.get("benign_causes_assessed")))]
    for role in ROLES:
        v = verified.get(role) or {}
        assessed = bool(v.get("assessed"))
        row += [float(assessed), float(v.get("score", 0.0)) if assessed else 0.0]
    diagnosis = decision.get("diagnosis")
    row += [float(diagnosis == label) for label in LABELS]
    row += [float(decision.get("debate_rounds_used") or trace.get("debate_rounds", 0) or 0), float(len(trace.get("corrections", [])))]
    return row


def macro(y, p, w=None):
    return f1_score(y, p, labels=LABELS, average="macro", sample_weight=w, zero_division=0)


def summary(y, p, detailed, w):
    y, p = np.asarray(y), np.asarray(p)
    benign, mal, unc = y == "benign", y == "malicious", y == "insufficient_evidence"
    return {"macro_f1": round(macro(y, p), 4), "macro_f1_prior_reweighted": round(macro(y, p, w), 4),
            "benign_false_accusations": f"{int(((p == 'malicious') & benign).sum())}/{int(benign.sum())}",
            "malicious_detected": f"{int(((p == 'malicious') & mal).sum())}/{int(mal.sum())}",
            "uncertain_accused": f"{int(((p == 'malicious') & unc).sum())}/{int(unc.sum())}",
            "insufficient_outputs": int((p == "insufficient_evidence").sum()),
            "by_detailed_label": {lab: dict(Counter(p[detailed == lab])) for lab in sorted(set(detailed))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=ROOT / "artifacts/local/runs/rule_baseline_check300")
    parser.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/hybrid/report.json")
    args = parser.parse_args()
    policy = load_policy(ROOT / "configs/decision_policy.json")
    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    _, relays, _ = scoring_side(DEFAULT_ARCHIVE)
    manifest, traces = load_traces(args.run_dir, "collaborative")
    ids = sorted(traces)
    if any(halves[c] != "check" for c in ids):
        raise SystemExit("Trace cases must all be check-half windows")
    cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    fit_ids = [c for c, h in halves.items() if h == "fit" and cases[c].status != "invalid_input"]
    forest = make_model(params).fit(np.vstack([extract_features(cases[c]) for c in fit_ids]),
                                    [truth[c]["diagnosis"] for c in fit_ids])
    order = list(forest.classes_)
    proba = forest.predict_proba(np.vstack([extract_features(cases[c]) for c in ids]))
    b2_prob = proba[:, [order.index(l) for l in LABELS]]
    c0 = [LABELS[i] for i in b2_prob.argmax(axis=1)]
    x1 = np.hstack([b2_prob, np.asarray([rule_features(cases[c], policy) for c in ids])])
    x2 = np.hstack([x1, np.asarray([agent_features(traces[c][1]) for c in ids])])
    y = np.asarray([truth[c]["diagnosis"] for c in ids])
    detailed = np.asarray([truth[c]["detailed_label"] for c in ids])
    groups = np.asarray([relays[c] for c in ids])
    natural = Counter(t["detailed_label"] for t in truth.values())
    sample = Counter(detailed)
    w = np.asarray([natural[d] / sum(natural.values()) / (sample[d] / len(ids)) for d in detailed])
    preds = {"C0_B2": np.asarray(c0)}
    for name, x in (("C1_selector_no_agents", x1), ("C2_hybrid", x2)):
        p = np.empty(len(ids), dtype=object)
        for train, test in GroupKFold(n_splits=5).split(x, y, groups):
            model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=5000)).fit(x[train], y[train])
            p[test] = model.predict(x[test])
        preds[name] = p.astype(str)
    report = {"declaration": "artifacts/dev/hybrid/declaration.json", "run_id": manifest["run_id"], "windows": len(ids),
              "relays": len(set(groups)), "results": {k: summary(y, v, detailed, w) for k, v in preds.items()}}
    rng = np.random.default_rng(630)
    unique = np.unique(groups)
    index = {g: np.flatnonzero(groups == g) for g in unique}
    diffs = {"C1-C0": [], "C2-C0": [], "C2-C1": []}
    for _ in range(2000):
        pick = np.concatenate([index[g] for g in rng.choice(unique, size=len(unique), replace=True)])
        f = {k: macro(y[pick], v[pick]) for k, v in preds.items()}
        diffs["C1-C0"].append(f["C1_selector_no_agents"] - f["C0_B2"])
        diffs["C2-C0"].append(f["C2_hybrid"] - f["C0_B2"])
        diffs["C2-C1"].append(f["C2_hybrid"] - f["C1_selector_no_agents"])
    r = report["results"]
    report["paired_bootstrap_macro_f1_difference"] = {k: {"point": round(float(np.mean(v)), 4),
                                                          "ci95": [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]}
                                                      for k, v in diffs.items()}
    unc = lambda name: int(r[name]["uncertain_accused"].split("/")[0])
    fa = lambda name: int(r[name]["benign_false_accusations"].split("/")[0]) / int(r[name]["benign_false_accusations"].split("/")[1])
    report["decisions"] = {
        "agents_add_information": report["paired_bootstrap_macro_f1_difference"]["C2-C1"]["ci95"][0] > 0,
        "hybrid_eligible_for_a_validation_design": (r["C2_hybrid"]["macro_f1"] >= r["C0_B2"]["macro_f1"] + 0.01
                                                    and r["C2_hybrid"]["macro_f1_prior_reweighted"] >= r["C0_B2"]["macro_f1_prior_reweighted"] + 0.01
                                                    and fa("C2_hybrid") <= 0.05 and unc("C2_hybrid") <= unc("C0_B2") + 2)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for name, s in r.items():
        print(name, {k: v for k, v in s.items() if k != "by_detailed_label"})
    print(json.dumps(report["paired_bootstrap_macro_f1_difference"]), report["decisions"])


if __name__ == "__main__":
    main()
