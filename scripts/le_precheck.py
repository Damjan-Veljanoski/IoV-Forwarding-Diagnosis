"""T38 pre-check of the drafted learned-evidence rules (artifacts/dev/learned_evidence/declaration_draft.json).

relay_train fit half only, out-of-fold detailed-label scores (B2 model definition, T33 relay folds). Compares:
B2 out of fold; N, the non-agent rule on the learned scores (t_mal selected on these same scores, so optimistic);
S, simulated score-following specialists under the drafted citation rules and the unchanged arbiter without the gate
(link/congestion/witness take the stance their own learned score dictates, verification 1, fixed report scores;
mobility follows its raw rule checks through the real verifier, in two variants); and the exact maximum macro-F1 over
all assignments the drafted rules permit. No agents, no LLM calls."""
import itertools
import json
from collections import Counter
from pathlib import Path
import sys

import numpy as np
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from build_ft_data import usable  # noqa: E402
from ft1_eval import summary  # noqa: E402
from ft_design_audit import KIND_SCORE, report_for  # noqa: E402
from ft_exact_ceiling import macro as conf_macro  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import arbitrate, load_policy, rule_checks, triage  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from train_analysis import scoring_side  # noqa: E402

DET = ["honest_congestion_full_queue", "honest_link_degradation", "honest_normal", "malicious_blackhole",
       "malicious_selective_forwarding", "uncertain_needs_more_evidence"]
NOGATE = {"passed": True}


def learned_report(p, coverage):
    kind = "supports" if p >= 0.5 else "opposes"
    score, conf = KIND_SCORE[kind]
    return {"score": score, "confidence": conf, "coverage": coverage, "verification": 1.0 if coverage > 0 else 0.0,
            "assessed": coverage > 0, "abstain": coverage <= 0}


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
    X = np.vstack([extract_features(c) for c in valid])
    yd = np.array([truth[c.case_id]["detailed_label"] for c in valid]); fv = np.array([folds[c.case_id] for c in valid])
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    P = np.zeros((len(valid), len(DET)))
    for k in range(5):
        m = make_model(params).fit(X[fv != k], yd[fv != k]); order = list(m.classes_)
        P[fv == k] = m.predict_proba(X[fv == k])[:, [order.index(l) for l in DET]]
    sc = {c.case_id: {"link": P[i, 1], "congestion": P[i, 0], "normal": P[i, 2], "malicious": P[i, 3] + P[i, 4],
                      "unresolved": P[i, 5]} for i, c in enumerate(valid)}
    tri = {c.case_id: triage(c, policy)["closed"] for c in valid}
    out = {"windows": len(cases), "note": "fit half, out-of-fold learned scores; N's threshold is selected on the same scores (optimistic)"}

    # N: non-agent rule on the learned scores, same triage.
    def n_rule(s, t_mal):
        agg = {"benign": s["link"] + s["congestion"] + s["normal"], "malicious": s["malicious"], "insufficient_evidence": s["unresolved"]}
        if agg["malicious"] < t_mal:
            agg.pop("malicious")  # fallback: argmax over the remaining two
        return max(agg, key=agg.get)
    best = None
    for t in np.round(np.arange(0.30, 0.801, 0.05), 2):
        pred = {c.case_id: None for c in cases}
        for c in valid:
            pred[c.case_id] = "benign" if tri[c.case_id] else n_rule(sc[c.case_id], t)
        s = summary(pred, truth); n, d = map(int, s["benign_false_accusations"].split("/"))
        if n / d <= 0.05 and (best is None or s["macro_f1"] >= best[1]["macro_f1"]):
            best = (float(t), s)
    out["N_learned_rule"] = {"t_mal": best[0], **{k: best[1][k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")}}
    b2 = {c.case_id: None for c in cases}
    yv = np.array([truth[c.case_id]["diagnosis"] for c in valid])
    for k in range(5):
        m = make_model(params).fit(X[fv != k], yv[fv != k])
        for c, p in zip([c for c in valid if folds[c.case_id] == k], m.predict(X[fv == k])):
            b2[c.case_id] = p
    out["B2_oof"] = {k: summary(b2, truth)[k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")}

    # S: simulated score-following specialists; and exact maximum under the drafted rules.
    for variant in ("mobility_follows_rules", "mobility_never_supports"):
        pred = {c.case_id: None for c in cases}; fixed, groups = Counter(), Counter(); reasons = Counter()
        for c in valid:
            y = truth[c.case_id]["diagnosis"]
            if tri[c.case_id]:
                pred[c.case_id] = "benign"; fixed[(y, "benign")] += 1; continue
            s = sc[c.case_id]; verified = {}
            cov = {r: EVIDENCE_TOOLS[r](c)["coverage"]["fraction"] for r in EVIDENCE_TOOLS}
            for role in ("link", "congestion"):
                verified[role] = learned_report(s[role], cov[role])
            verified["witness"] = learned_report(s["malicious"], cov["witness"])
            view = EVIDENCE_TOOLS["mobility"](c); checks = rule_checks(view, "mobility", policy); u = usable(checks)
            holds, against = any(x["holds"] for x in u), any(not x["holds"] for x in u)
            mk = ("supports" if holds else "opposes" if against else "abstain") if variant == "mobility_follows_rules" \
                else ("opposes" if against else "abstain")
            verified["mobility"] = report_for(c, "mobility", mk, checks, cov["mobility"], policy)
            d = arbitrate(verified, NOGATE, policy)["diagnosis"]; pred[c.case_id] = d
            # Reachability under the drafted rules (any stance a role may verify).
            mob_active = holds or against
            benign_ok = (s["link"] >= 0.5 and cov["link"] * 0.7225 >= 0.5) or (s["congestion"] >= 0.5 and cov["congestion"] * 0.7225 >= 0.5) \
                or (variant == "mobility_follows_rules" and holds and cov["mobility"] * 0.7225 >= 0.5)
            mal_ok = s["malicious"] >= 0.5 and cov["witness"] * 0.7225 >= policy["theta_high"] and mob_active and cov["mobility"] >= policy["kappa_min"]
            reach = {"insufficient_evidence"} | ({"benign"} if benign_ok else set()) | ({"malicious"} if mal_ok else set())
            if y in reach:
                fixed[(y, y)] += 1
            else:
                groups[(y, tuple(sorted(reach)))] += 1
                reasons[f"{truth[c.case_id]['detailed_label']}: " + ("no own-cause score >= 0.5" if y == "benign" else
                        "p_malicious < 0.5" if s["malicious"] < 0.5 else "mobility abstains (accusation needs all benign roles assessed)")] += 1
        sm = summary(pred, truth)
        keys = list(groups); bestc = 0.0
        def splits(n, k):
            if k == 1:
                yield (n,); return
            for i in range(n + 1):
                for rest in splits(n - i, k - 1):
                    yield (i,) + rest
        for combo in itertools.product(*[list(splits(groups[g], len(g[1]))) for g in keys]):
            conf = Counter(fixed)
            for g, sp in zip(keys, combo):
                for o, n in zip(g[1], sp):
                    conf[(g[0], o)] += n
            for cid in [c.case_id for c in cases if c.status == "invalid_input"]:
                conf[(truth[cid]["diagnosis"], "failed")] += 1
            bestc = max(bestc, conf_macro(conf)[0])
        out[f"S_score_following|{variant}"] = {k: sm[k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")}
        out[f"exact_max_drafted_rules|{variant}"] = round(bestc, 4)
        out[f"unreachable|{variant}"] = dict(reasons)
    (ROOT / "artifacts/dev/learned_evidence").mkdir(parents=True, exist_ok=True)
    (ROOT / "artifacts/dev/learned_evidence/precheck.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
