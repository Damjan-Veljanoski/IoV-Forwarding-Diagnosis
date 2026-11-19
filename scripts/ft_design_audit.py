"""T33 joint target-and-arbiter audit (declared in artifacts/dev/ft_audit/declaration.json).

On relay_train fit-half windows with relay-grouped 5-fold splits: for 3 target schemes x 4 arbiter variants, score
(1) perfect target reports and (2) out-of-fold learned proxies (one HistGradientBoosting classifier per role on that
role's own evidence view) through the real verifier and arbiter, against B2 fitted on the same folds. Labels build
targets and score results only; relay IDs only form folds. Nothing here enters an inference path."""

import json
import re
from collections import Counter
from pathlib import Path
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from build_ft_data import CAUSE_OF_LABEL, rationale, usable  # noqa: E402
from ft1_eval import summary  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import arbitrate, citation_index, load_policy, rule_checks, triage, verify_report, witness_gate  # noqa: E402
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from train_analysis import scoring_side  # noqa: E402

ROLES = ("link", "congestion", "mobility", "witness")
BENIGN = ("link", "congestion", "mobility")
SCHEMES = ("ft1", "evidence_benign", "verdict_consistent")
ARBITERS = ("A0", "A1", "A2", "A3")
KIND_SCORE = {"supports": (0.85, 0.85), "opposes": (0.1, 0.85), "abstain": (0.5, 0.3)}


def target_kind(role, label, holds, against, scheme):
    cause, gen = CAUSE_BY_ROLE[role], CAUSE_OF_LABEL[label]
    ft1 = "supports" if gen == cause and holds else "opposes" if gen not in (cause, "insufficient") and against else "abstain"
    if scheme == "ft1" or role == "witness":
        return ft1
    if scheme == "evidence_benign":
        return ("supports" if holds else "abstain") if gen == cause else ("opposes" if against else "abstain")
    # verdict_consistent: as ft1, except honest_normal windows, where every benign role with a holding check supports
    if gen is None:
        return "supports" if holds else "opposes" if against else "abstain"
    return ft1


def report_for(case, role, kind, checks, coverage, policy):
    u = usable(checks)
    pool = {"supports": [c for c in u if c["holds"]], "opposes": [c for c in u if not c["holds"]], "abstain": []}[kind][:3]
    cited = [{"field": c["reference"], "value": c["value"], "supports": CAUSE_BY_ROLE[role], "stance": kind} for c in pool]
    score, conf = KIND_SCORE[kind]
    report = {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": score, "confidence": conf, "coverage": coverage,
              "evidence_cited": cited, "abstain": kind == "abstain", "rationale": rationale(cited, checks)}
    return verify_report(case, role, report, policy)


def decide(verified, gate, policy, arbiter):
    g = gate if arbiter in ("A0", "A2") else {"passed": True}
    out = arbitrate(verified, g, policy)
    d = out["diagnosis"]
    if arbiter in ("A2", "A3") and d != "malicious":
        s = out["cause_support"]
        if s["malicious"] >= policy["theta_high"] and max(s[c] for c in BENIGN) < policy["theta_benign"] and g["passed"]:
            d = "malicious"
    return d


def features(view, checks):
    pooled = {}
    for ref, v in citation_index(view).items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and np.isnan(v)):
            continue
        pooled.setdefault(re.sub(r"\[\d*\]", "[]", ref), []).append(float(v))
    f = {}
    for ref, vs in pooled.items():
        f[ref + "|max"], f[ref + "|min"], f[ref + "|n"] = max(vs), min(vs), len(vs)
    u = usable(checks)
    f["rules|holds"], f["rules|against"] = sum(c["holds"] for c in u), sum(not c["holds"] for c in u)
    for c in u:
        k = "rule|" + re.sub(r"\[\d*\]", "[]", c["reference"])
        f[k] = max(f.get(k, 0), float(bool(c["holds"])))
    return f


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
    # B2 comparator out of fold on the same relay folds.
    valid = [c for c in cases if c.status != "invalid_input"]
    X = np.vstack([extract_features(c) for c in valid]); y = np.array([truth[c.case_id]["diagnosis"] for c in valid])
    fv = np.array([folds[c.case_id] for c in valid])
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    b2 = {c.case_id: None for c in cases}
    for k in range(5):
        m = make_model(params).fit(X[fv != k], y[fv != k])
        for c, p in zip([c for c in valid if folds[c.case_id] == k], m.predict(X[fv == k])):
            b2[c.case_id] = p
    out = {"declaration": "artifacts/dev/ft_audit/declaration.json", "windows": len(cases), "folds": 5,
           "b2_oof": summary(b2, truth), "designs": {}, "role_oof_balanced_accuracy": {}}
    print("B2 OOF", {k: out["b2_oof"][k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused")})
    # Per-window role views, checks, targets and features for windows that reach the specialists.
    base_pred, rows = {}, {}
    for c in cases:
        if c.status == "invalid_input":
            base_pred[c.case_id] = None; continue
        if triage(c, policy)["closed"]:
            base_pred[c.case_id] = "benign"; continue
        label = truth[c.case_id]["detailed_label"]; r = {"gate": witness_gate(c, policy), "case": c, "roles": {}}
        for role in ROLES:
            view = EVIDENCE_TOOLS[role](c); checks = rule_checks(view, role, policy); u = usable(checks)
            holds, against = [x for x in u if x["holds"]], [x for x in u if not x["holds"]]
            r["roles"][role] = {"checks": checks, "coverage": view["coverage"]["fraction"], "features": features(view, checks),
                                "target": {s: target_kind(role, label, holds, against, s) for s in SCHEMES}}
        rows[c.case_id] = r
    agent_ids = sorted(rows)
    print("windows", len(cases), "reach specialists", len(agent_ids))
    # Out-of-fold learned proxies per role and scheme.
    proxy = {s: {cid: {} for cid in agent_ids} for s in SCHEMES}
    fa = np.array([folds[c] for c in agent_ids])
    for role in ROLES:
        keys = sorted({k for cid in agent_ids for k in rows[cid]["roles"][role]["features"]})
        F = np.array([[rows[cid]["roles"][role]["features"].get(k, np.nan) for k in keys] for cid in agent_ids])
        for s in SCHEMES:
            t = np.array([rows[cid]["roles"][role]["target"][s] for cid in agent_ids]); pred = np.empty_like(t)
            for k in range(5):
                tr = fa != k
                if len(set(t[tr])) == 1:
                    pred[fa == k] = t[tr][0]; continue
                pred[fa == k] = HistGradientBoostingClassifier(max_iter=200, random_state=0).fit(F[tr], t[tr]).predict(F[fa == k])
            for cid, p in zip(agent_ids, pred):
                proxy[s][cid][role] = p
            out["role_oof_balanced_accuracy"][f"{s}|{role}"] = {"balanced_accuracy": round(balanced_accuracy_score(t, pred), 3),
                                                                "targets": dict(Counter(t.tolist())), "predicted": dict(Counter(pred.tolist())),
                                                                "recall_by_target": {k: round(float((pred[t == k] == k).mean()), 3) for k in sorted(set(t.tolist()))}}
            print(s, role, out["role_oof_balanced_accuracy"][f"{s}|{role}"])
    for s in SCHEMES:
        for mode in ("perfect", "learned_proxy"):
            verified = {}
            for cid in agent_ids:
                r = rows[cid]
                kinds = {role: r["roles"][role]["target"][s] for role in ROLES} if mode == "perfect" else proxy[s][cid]
                verified[cid] = {role: report_for(r["case"], role, kinds[role], r["roles"][role]["checks"], r["roles"][role]["coverage"], policy)
                                 for role in ROLES}
            for a in ARBITERS:
                pred = dict(base_pred)
                for cid in agent_ids:
                    pred[cid] = decide(verified[cid], rows[cid]["gate"], policy, a)
                key = f"{s}|{a}|{mode}"
                out["designs"][key] = summary(pred, truth)
                print(key, {k: out["designs"][key][k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")})
    b2f = out["b2_oof"]["macro_f1"]
    def fa_rate(sm):
        n, d = sm["benign_false_accusations"].split("/"); return int(n) / int(d)
    out["go_evaluation"] = {}
    for s in SCHEMES:
        for a in ARBITERS:
            p, l = out["designs"][f"{s}|{a}|perfect"], out["designs"][f"{s}|{a}|learned_proxy"]
            out["go_evaluation"][f"{s}|{a}"] = {"perfect_ge_0.95": p["macro_f1"] >= 0.95,
                                                "proxy_beats_b2_oof": l["macro_f1"] > b2f, "proxy_fa_le_5pct": fa_rate(l) <= 0.05,
                                                "go": p["macro_f1"] >= 0.95 and l["macro_f1"] > b2f and fa_rate(l) <= 0.05}
    out["any_go"] = any(v["go"] for v in out["go_evaluation"].values())
    print("any_go", out["any_go"])
    (ROOT / "artifacts/dev/ft_audit/design_audit.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
