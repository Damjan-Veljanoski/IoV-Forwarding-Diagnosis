"""T35 B2-margin deferral experiment (declared in artifacts/dev/deferral/declaration.json).

Step 1 fixes the deferral threshold from B2's out-of-fold probabilities on the relay_train fit half only (no agent
output read). Step 2 applies it to C0 (B2 fitted on the whole fit half) on the 300 check-half windows and scores four
arms: B2 alone, B2 abstaining on deferred windows, and B2 deferring to the saved collaborative or single-agent
diagnoses of run T10-20261118T203256089133Z. Labels and relay IDs are read on the scoring side only."""

import json
from collections import Counter
from pathlib import Path
import sys

import numpy as np
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from hybrid_eval import LABELS, macro, summary  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from train_analysis import scoring_side  # noqa: E402

RUN_DIR = ROOT / "artifacts/local/runs/rule_baseline_check300"
RUN_ID = "T10-20261118T203256089133Z"
MIN_DEFERRED, MAX_ACC = 30, 0.50


def margins(proba):
    s = np.sort(proba, axis=1)
    return s[:, -1] - s[:, -2]


def choose_threshold(m, correct):
    order = np.argsort(m, kind="stable")
    ms, cs = m[order], correct[order]
    best = None
    for i in range(len(ms)):
        if i + 1 < len(ms) and ms[i + 1] == ms[i]:
            continue  # D(m) includes every window with margin <= m
        n = i + 1
        acc = cs[:n].mean()
        if n >= MIN_DEFERRED and acc <= MAX_ACC:
            best = {"m_star": float(ms[i]), "deferred": n, "b2_accuracy_in_deferred": round(float(acc), 4)}
    return best


def paired(base, new, y):
    b, n = base == y, new == y
    return {"repaired": int((~b & n).sum()), "spoiled": int((b & ~n).sum()), "net": int(n.sum() - b.sum())}


def main():
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    _, relays, _ = scoring_side(DEFAULT_ARCHIVE)
    cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)}

    # Step 1: threshold from B2 alone, fit half, out of fold (folds as scripts/ft_design_audit.py).
    fit_all = [c.case_id for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if halves[c.case_id] == "fit"]
    folds = {}
    for k, (_, te) in enumerate(GroupKFold(5).split(fit_all, groups=[relays[c] for c in fit_all])):
        for i in te:
            folds[fit_all[i]] = k
    fit = [c for c in fit_all if cases[c].status != "invalid_input"]
    X = np.vstack([extract_features(cases[c]) for c in fit]); y = np.array([truth[c]["diagnosis"] for c in fit])
    fv = np.array([folds[c] for c in fit])
    oof = np.zeros((len(fit), 3))
    for k in range(5):
        model = make_model(params).fit(X[fv != k], y[fv != k])
        order = list(model.classes_)
        oof[fv == k] = model.predict_proba(X[fv == k])[:, [order.index(l) for l in LABELS]]
    oof_pred = np.array([LABELS[i] for i in oof.argmax(axis=1)])
    m_fit = margins(oof)
    threshold = choose_threshold(m_fit, oof_pred == y)
    report = {"declaration": "artifacts/dev/deferral/declaration.json", "run_id": RUN_ID,
              "threshold_step": {"fit_windows": len(fit), "oof_b2_macro_f1": round(macro(y, oof_pred), 4),
                                 "rule": f"largest m with |D(m)| >= {MIN_DEFERRED} and B2 accuracy in D(m) <= {MAX_ACC}",
                                 "result": threshold,
                                 "fit_deferral_rate": round(threshold["deferred"] / len(fit), 4) if threshold else 0.0}}
    print("threshold", report["threshold_step"])

    # Step 2: check windows. Agent outputs are read only from here on.
    rows = [json.loads(l) for l in (RUN_DIR / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
    if {r["run_id"] for r in rows} != {RUN_ID}:
        raise SystemExit("unexpected run id")
    agent = {(r["method"], r["case_id"]): r for r in rows if r["repetition"] == 0}
    ids = sorted({r["case_id"] for r in rows})
    if any(halves[c] != "check" for c in ids) or len(ids) != 300:
        raise SystemExit("expected the 300 check-half windows")
    if any(agent[(meth, c)]["execution_status"] != "completed" for meth in ("collaborative", "single_agent") for c in ids):
        raise SystemExit("incomplete agent outputs")
    # C0 exactly as T30 (scripts/hybrid_eval.py): same row order, so the same fitted forest.
    c0_ids = [c for c, h in halves.items() if h == "fit" and cases[c].status != "invalid_input"]
    c0 = make_model(params).fit(np.vstack([extract_features(cases[c]) for c in c0_ids]), [truth[c]["diagnosis"] for c in c0_ids])
    order = list(c0.classes_)
    proba = c0.predict_proba(np.vstack([extract_features(cases[c]) for c in ids]))[:, [order.index(l) for l in LABELS]]
    arm1 = np.array([LABELS[i] for i in proba.argmax(axis=1)])
    m_chk = margins(proba)
    deferred = m_chk <= threshold["m_star"] if threshold else np.zeros(len(ids), bool)
    yc = np.array([truth[c]["diagnosis"] for c in ids]); detailed = np.array([truth[c]["detailed_label"] for c in ids])
    groups = np.array([relays[c] for c in ids])
    natural = Counter(t["detailed_label"] for t in truth.values()); sample = Counter(detailed)
    w = np.array([natural[d] / sum(natural.values()) / (sample[d] / len(ids)) for d in detailed])
    arms = {"arm1_B2": arm1, "arm2_B2_abstain": np.where(deferred, "insufficient_evidence", arm1)}
    for name, meth in (("arm3_B2_collaborative", "collaborative"), ("arm4_B2_single_agent", "single_agent")):
        arms[name] = np.array([agent[(meth, c)]["diagnosis"] if d else a for c, d, a in zip(ids, deferred, arm1)])
    report["check"] = {"windows": len(ids), "relays": len(set(groups)), "deferred": int(deferred.sum()),
                       "deferral_rate": round(float(deferred.mean()), 4),
                       "b2_accuracy_in_deferred": round(float((arm1[deferred] == yc[deferred]).mean()), 4) if deferred.any() else None,
                       "deferred_by_detailed_label": dict(Counter(detailed[deferred])),
                       "b2_errors_total": int((arm1 != yc).sum()), "b2_errors_in_deferred": int((arm1[deferred] != yc[deferred]).sum())}
    report["results"] = {k: summary(yc, v, detailed, w) for k, v in arms.items()}
    report["paired_changes"] = {"arm2_vs_arm1": paired(arm1, arms["arm2_B2_abstain"], yc),
                                "arm3_vs_arm1": paired(arm1, arms["arm3_B2_collaborative"], yc),
                                "arm4_vs_arm1": paired(arm1, arms["arm4_B2_single_agent"], yc),
                                "arm3_vs_arm2": paired(arms["arm2_B2_abstain"], arms["arm3_B2_collaborative"], yc),
                                "arm4_vs_arm2": paired(arms["arm2_B2_abstain"], arms["arm4_B2_single_agent"], yc)}
    report["added_llm_cost_deferred_only"] = {
        meth: {k: round(float(sum(agent[(meth, c)][k] or 0 for c, d in zip(ids, deferred) if d)), 1)
               for k in ("agent_calls", "prompt_tokens", "completion_tokens", "runtime_s")}
        for meth in ("collaborative", "single_agent")}
    rng = np.random.default_rng(630)
    unique = np.unique(groups); index = {g: np.flatnonzero(groups == g) for g in unique}
    pairs = {"arm3-arm1": ("arm3_B2_collaborative", "arm1_B2"), "arm2-arm1": ("arm2_B2_abstain", "arm1_B2"),
             "arm3-arm2": ("arm3_B2_collaborative", "arm2_B2_abstain"), "arm4-arm1": ("arm4_B2_single_agent", "arm1_B2"),
             "arm4-arm2": ("arm4_B2_single_agent", "arm2_B2_abstain")}
    diffs = {k: [] for k in pairs}
    for _ in range(2000):
        pick = np.concatenate([index[g] for g in rng.choice(unique, size=len(unique), replace=True)])
        f = {k: macro(yc[pick], v[pick]) for k, v in arms.items()}
        for k, (a, b) in pairs.items():
            diffs[k].append(f[a] - f[b])
    report["paired_bootstrap_macro_f1_difference"] = {
        k: {"point": round(macro(yc, arms[a]) - macro(yc, arms[b]), 4), "bootstrap_mean": round(float(np.mean(diffs[k])), 4),
            "ci95": [round(float(np.percentile(diffs[k], 2.5)), 4), round(float(np.percentile(diffs[k], 97.5)), 4)]}
        for k, (a, b) in pairs.items()}
    r = report["results"]
    num = lambda arm, key: int(r[arm][key].split("/")[0])
    a1, a2, a3 = r["arm1_B2"], r["arm2_B2_abstain"], r["arm3_B2_collaborative"]
    crit = {"arm3_ge_arm1_plus_0.01_sample": a3["macro_f1"] >= a1["macro_f1"] + 0.01,
            "arm3_ge_arm1_plus_0.01_reweighted": a3["macro_f1_prior_reweighted"] >= a1["macro_f1_prior_reweighted"] + 0.01,
            "arm3_gt_arm2": a3["macro_f1"] > a2["macro_f1"],
            "arm3_fa_le_7_of_150": num("arm3_B2_collaborative", "benign_false_accusations") <= 7,
            "arm3_uncertain_accused_le_arm1": num("arm3_B2_collaborative", "uncertain_accused") <= num("arm1_B2", "uncertain_accused")}
    ci = report["paired_bootstrap_macro_f1_difference"]["arm3-arm1"]["ci95"]
    report["decisions"] = {"criteria": crit, "eligible_for_one_validation_pass": all(crit.values()),
                           "arm3_vs_arm1_interval_excludes_zero": ci[0] > 0,
                           "arm2_beats_arm1": a2["macro_f1"] > a1["macro_f1"]}
    out = ROOT / "artifacts/dev/deferral/report.json"
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report["check"]))
    for k, s in r.items():
        print(k, {x: s[x] for x in ("macro_f1", "macro_f1_prior_reweighted", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")})
    print(json.dumps(report["paired_changes"])); print(json.dumps(report["paired_bootstrap_macro_f1_difference"]))
    print(json.dumps(report["added_llm_cost_deferred_only"])); print(json.dumps(report["decisions"]))


if __name__ == "__main__":
    main()
