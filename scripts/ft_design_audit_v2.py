"""T36 target-design audit v2 (declared in artifacts/dev/ft_audit/declaration_t36_target_v2.json).

Same windows, folds, verifier, arbiter variants, proxy model and report construction as T33
(scripts/ft_design_audit.py), with a new 'verdict_inverse' target design and two evidence-access settings for the
learned proxies: each role's own view, or the union of all four views. Labels build targets and score results only."""

import json
from collections import Counter
from pathlib import Path
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from build_ft_data import usable  # noqa: E402
from ft1_eval import summary  # noqa: E402
from hybrid_eval import macro  # noqa: E402
from ft_design_audit import ARBITERS, ROLES, decide, features, report_for, target_kind  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, rule_checks, triage, witness_gate  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from train_analysis import scoring_side  # noqa: E402

SCHEMES = ("ft1", "verdict_inverse")
ACCESS = ("own", "full")


def verdict_inverse(role, diagnosis, holds, against):
    if diagnosis == "insufficient_evidence":
        return "abstain"
    if role == "witness":
        if diagnosis == "malicious":
            return "supports" if holds else "abstain"
        return "opposes" if against else "abstain"
    if diagnosis == "malicious":
        return "opposes" if against else "abstain"
    return "supports" if holds else "opposes" if against else "abstain"


def fa_rate(s):
    n, d = s["benign_false_accusations"].split("/")
    return int(n) / int(d)


def main():
    policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
    halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    _, relays, _ = scoring_side(DEFAULT_ARCHIVE)
    cases = [c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if halves[c.case_id] == "fit"]
    ids = [c.case_id for c in cases]
    folds = {}
    for k, (_, te) in enumerate(GroupKFold(5).split(ids, groups=[relays[c] for c in ids])):
        for i in te:
            folds[ids[i]] = k
    valid = [c for c in cases if c.status != "invalid_input"]
    X = np.vstack([extract_features(c) for c in valid]); y = np.array([truth[c.case_id]["diagnosis"] for c in valid])
    fv = np.array([folds[c.case_id] for c in valid])
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    b2 = {c.case_id: None for c in cases}
    for k in range(5):
        m = make_model(params).fit(X[fv != k], y[fv != k])
        for c, p in zip([c for c in valid if folds[c.case_id] == k], m.predict(X[fv == k])):
            b2[c.case_id] = p
    out = {"declaration": "artifacts/dev/ft_audit/declaration_t36_target_v2.json", "windows": len(cases), "folds": 5,
           "b2_oof": summary(b2, truth), "designs": {}, "role_oof": {}, "target_counts": {}}
    b2f = out["b2_oof"]["macro_f1"]
    print("B2 OOF", {k: out["b2_oof"][k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused")})

    base_pred, rows = {}, {}
    for c in cases:
        if c.status == "invalid_input":
            base_pred[c.case_id] = None; continue
        if triage(c, policy)["closed"]:
            base_pred[c.case_id] = "benign"; continue
        t = truth[c.case_id]; r = {"gate": witness_gate(c, policy), "case": c, "roles": {}}
        for role in ROLES:
            view = EVIDENCE_TOOLS[role](c); checks = rule_checks(view, role, policy); u = usable(checks)
            holds, against = [x for x in u if x["holds"]], [x for x in u if not x["holds"]]
            r["roles"][role] = {"checks": checks, "coverage": view["coverage"]["fraction"], "features": features(view, checks),
                                "target": {"ft1": target_kind(role, t["detailed_label"], holds, against, "ft1"),
                                           "verdict_inverse": verdict_inverse(role, t["diagnosis"], holds, against)}}
        rows[c.case_id] = r
    agent_ids = sorted(rows)
    fa = np.array([folds[c] for c in agent_ids])
    print("windows", len(cases), "reach specialists", len(agent_ids))

    # Feature matrices per role and access setting.
    mats = {}
    for role in ROLES:
        keys = sorted({k for cid in agent_ids for k in rows[cid]["roles"][role]["features"]})
        mats[(role, "own")] = np.array([[rows[cid]["roles"][role]["features"].get(k, np.nan) for k in keys] for cid in agent_ids])
    full = np.hstack([mats[(role, "own")] for role in ROLES])
    for role in ROLES:
        mats[(role, "full")] = full

    proxy = {(s, a): {cid: {} for cid in agent_ids} for s in SCHEMES for a in ACCESS}
    for s in SCHEMES:
        for role in ROLES:
            t = np.array([rows[cid]["roles"][role]["target"][s] for cid in agent_ids])
            out["target_counts"][f"{s}|{role}"] = dict(Counter(t.tolist()))
            for a in ACCESS:
                F = mats[(role, a)]; pred = np.empty_like(t)
                for k in range(5):
                    tr = fa != k
                    if len(set(t[tr])) == 1:
                        pred[fa == k] = t[tr][0]; continue
                    pred[fa == k] = HistGradientBoostingClassifier(max_iter=200, random_state=0).fit(F[tr], t[tr]).predict(F[fa == k])
                for cid, p in zip(agent_ids, pred):
                    proxy[(s, a)][cid][role] = p
                key = f"{s}|{a}|{role}"
                out["role_oof"][key] = {"balanced_accuracy": round(balanced_accuracy_score(t, pred), 3),
                                        "recall_by_target": {k: round(float((pred[t == k] == k).mean()), 3) for k in sorted(set(t.tolist()))}}
                print(key, out["role_oof"][key])

    cell_pred = {}
    for s in SCHEMES:
        for mode in ("perfect",) + tuple(f"proxy_{a}" for a in ACCESS):
            verified = {}
            for cid in agent_ids:
                r = rows[cid]
                kinds = {role: r["roles"][role]["target"][s] for role in ROLES} if mode == "perfect" else proxy[(s, mode[6:])][cid]
                verified[cid] = {role: report_for(r["case"], role, kinds[role], r["roles"][role]["checks"], r["roles"][role]["coverage"], policy)
                                 for role in ROLES}
            for arb in ARBITERS:
                pred = dict(base_pred)
                for cid in agent_ids:
                    pred[cid] = decide(verified[cid], rows[cid]["gate"], policy, arb)
                key = f"{s}|{arb}|{mode}"
                cell_pred[key] = pred
                sm = summary(pred, truth); sm["gap_to_b2"] = round(sm["macro_f1"] - b2f, 4)
                out["designs"][key] = sm
                print(key, {k: sm[k] for k in ("macro_f1", "gap_to_b2", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")})

    # Paired relay-clustered bootstrap of proxy - B2 macro-F1 on the fit half.
    order = [c.case_id for c in cases]
    yv = np.array([truth[c]["diagnosis"] for c in order]); groups = np.array([relays[c] for c in order])
    b2v = np.array([b2[c] or "failed" for c in order])
    unique = np.unique(groups); index = {g: np.flatnonzero(groups == g) for g in unique}
    rng = np.random.default_rng(630)
    picks = [np.concatenate([index[g] for g in rng.choice(unique, size=len(unique), replace=True)]) for _ in range(2000)]
    b2_boot = np.array([macro(yv[p], b2v[p]) for p in picks])
    ev = {}
    for s in SCHEMES:
        for arb in ARBITERS:
            for a in ACCESS:
                q = out["designs"][f"{s}|{arb}|proxy_{a}"]
                pv = np.array([cell_pred[f"{s}|{arb}|proxy_{a}"][c] or "failed" for c in order])
                d = np.array([macro(yv[p], pv[p]) for p in picks]) - b2_boot
                ev[f"{s}|{arb}|{a}"] = {"proxy_minus_b2": round(q["macro_f1"] - b2f, 4),
                                        "ci95": [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)],
                                        "proxy_beats_b2": q["macro_f1"] > b2f and fa_rate(q) <= 0.05}
                print("bootstrap", f"{s}|{arb}|{a}", ev[f"{s}|{arb}|{a}"])
    out["criteria"] = ev
    out["constructed_ceiling_reference"] = "artifacts/dev/ft_audit/rule_bound_fit.json (A0/A2 0.8621, A1/A3 0.9115)"
    own = any(v["proxy_beats_b2"] for k, v in ev.items() if k.endswith("|own"))
    full_ok = any(v["proxy_beats_b2"] for k, v in ev.items() if k.endswith("|full"))
    out["outcome"] = ("viable_current_architecture" if own else "viable_only_with_full_evidence" if full_ok else "not_viable")
    print("outcome", out["outcome"])
    (ROOT / "artifacts/dev/ft_audit/design_audit_v2.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
