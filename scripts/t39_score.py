"""T39 cross-role calibrated arbiter, FAR risk control, E3 role ablations & paired relay bootstrap.

Fits calibrated cross-role arbiters and FAR <= 5% accusation thresholds strictly on the 18 disjoint
fit-calibration relays, then scores ONCE on all 3,247 relay_train check-half windows and on the
check-300 subset against B2 Random Forest (fitted on all 88 fit-half relays).
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from scripts.t39_views import CLASS_CODES  # noqa: E402
from scripts.train_analysis import scoring_side  # noqa: E402

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]


def load_jsonl(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r["case_id"]: r for r in rows}


def p6_to_p3(p6):
    return np.column_stack([p6[:, 0] + p6[:, 1] + p6[:, 2], p6[:, 5], p6[:, 3] + p6[:, 4]])


def apply_far_threshold(p3, t_mal):
    """Predict malicious only when P(malicious) >= t_mal and it beats other classes; else argmax(benign, insuff)."""
    preds = []
    for b, u, m in p3:
        if m >= t_mal and m >= b and m >= u:
            preds.append("malicious")
        elif b >= u:
            preds.append("benign")
        else:
            preds.append("insufficient_evidence")
    return np.array(preds, dtype=object)


def select_far_threshold(p3_cal, y3_cal, cap=0.05):
    best_t, best_f1 = 0.5, -1.0
    ben = y3_cal == "benign"
    for t in np.round(np.arange(0.25, 0.851, 0.01), 2):
        pred = apply_far_threshold(p3_cal, t)
        far = float(((pred == "malicious") & ben).sum() / max(int(ben.sum()), 1))
        f1 = float(f1_score(y3_cal, pred, labels=CLASSES3, average="macro", zero_division=0))
        if far <= cap and (f1 > best_f1 or (f1 == best_f1 and t > best_t)):
            best_f1, best_t = f1, float(t)
    return best_t, round(best_f1, 4)


def metrics_dict(y3, pred, detailed):
    f1 = float(f1_score(y3, pred, labels=CLASSES3, average="macro", zero_division=0))
    per = f1_score(y3, pred, labels=CLASSES3, average=None, zero_division=0)
    ben, mal, unc = y3 == "benign", y3 == "malicious", y3 == "insufficient_evidence"
    fa, fa_d = int(((pred == "malicious") & ben).sum()), int(ben.sum())
    md, md_d = int(((pred == "malicious") & mal).sum()), int(mal.sum())
    ua, ua_d = int(((pred == "malicious") & unc).sum()), int(unc.sum())
    return {
        "windows": int(len(y3)),
        "macro_f1": round(f1, 4),
        "per_class_f1_b_i_m": [round(float(x), 4) for x in per],
        "benign_fa": f"{fa}/{fa_d} ({100*fa/max(fa_d,1):.2f}%)",
        "far_value": round(fa / max(fa_d, 1), 5),
        "malicious_detected": f"{md}/{md_d} ({100*md/max(md_d,1):.1f}%)",
        "uncertain_accused": f"{ua}/{ua_d}",
        "insufficient_outputs": int((pred == "insufficient_evidence").sum()),
        "by_detailed_label": {lbl: dict(Counter(pred[detailed == lbl].tolist())) for lbl in sorted(set(detailed.tolist()))},
    }


def paired_bootstrap(y3, pred_a, pred_b, groups, n_boot=2000, seed=630):
    unique = np.unique(groups)
    idx_map = {g: np.flatnonzero(groups == g) for g in unique}
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n_boot):
        pick = np.concatenate([idx_map[g] for g in rng.choice(unique, size=len(unique), replace=True)])
        fa = f1_score(y3[pick], pred_a[pick], labels=CLASSES3, average="macro", zero_division=0)
        fb = f1_score(y3[pick], pred_b[pick], labels=CLASSES3, average="macro", zero_division=0)
        diffs.append(fa - fb)
    diffs = np.array(diffs)
    point = float(f1_score(y3, pred_a, labels=CLASSES3, average="macro", zero_division=0)
                  - f1_score(y3, pred_b, labels=CLASSES3, average="macro", zero_division=0))
    return {"diff": round(point, 4), "ci95": [round(float(np.percentile(diffs, 2.5)), 4), round(float(np.percentile(diffs, 97.5)), 4)]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--check300", type=Path, default=ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    # Load saved specialist and single-agent probabilities
    role_cal = {r: load_jsonl(args.run_dir / r / "cal_probs.jsonl") for r in ROLES}
    role_chk = {r: load_jsonl(args.run_dir / r / "check_probs.jsonl") for r in ROLES}
    has_single = (args.run_dir / "single_agent" / "check_probs.jsonl").exists()
    if has_single:
        s_cal = load_jsonl(args.run_dir / "single_agent" / "cal_probs.jsonl")
        s_chk = load_jsonl(args.run_dir / "single_agent" / "check_probs.jsonl")

    cal_ids = sorted(role_cal["link"])
    chk_ids = sorted(role_chk["link"])
    check300_set = set(json.loads(args.check300.read_text(encoding="utf-8")))
    idx300 = np.array([cid in check300_set for cid in chk_ids])

    y3_cal = np.array([role_cal["link"][c]["diagnosis"] for c in cal_ids])
    g_cal = np.array([role_cal["link"][c]["relay"] for c in cal_ids])
    y3_chk = np.array([role_chk["link"][c]["diagnosis"] for c in chk_ids])
    d_chk = np.array([role_chk["link"][c]["detailed_label"] for c in chk_ids])
    g_chk = np.array([role_chk["link"][c]["relay"] for c in chk_ids])

    # Fit exact reference B2 Random Forest on ALL 88 fit-half relays (comparator)
    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t for t in load_truth(args.archive, TRAIN_SPLIT)}
    cases = {c.case_id: c for c in iter_cases(args.archive, TRAIN_SPLIT) if c.status != "invalid_input"}
    fit_ids = sorted(c for c, h in halves.items() if h == "fit" and c in cases)
    params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    b2_model = make_model(params).fit(np.vstack([extract_features(cases[c]) for c in fit_ids]),
                                      [truth[c]["diagnosis"] for c in fit_ids])
    b2_chk_pred = b2_model.predict(np.vstack([extract_features(cases[c]) for c in chk_ids]))

    def stack_features(data_by_role, ids, roles_used):
        # Concatenate 6 log-probabilities + 6 probabilities per role for clean linear & tree fusion
        blocks = []
        for r in roles_used:
            p = np.array([[data_by_role[r][c]["probs"][k] for k in CLASS_CODES] for c in ids], dtype=float)
            lp = np.log(np.clip(p, 1e-6, 1.0))
            blocks.append(np.hstack([p, lp]))
        return np.hstack(blocks)

    def fit_and_eval_arbiter(name, model_fn, roles_used):
        X_cal = stack_features(role_cal, cal_ids, roles_used)
        X_chk = stack_features(role_chk, chk_ids, roles_used)
        # OOF on the 18 cal relays for unbiased FAR threshold selection
        oof_p3 = np.zeros((len(cal_ids), 3))
        n_splits = min(5, len(set(g_cal)))
        for tr, te in GroupKFold(n_splits).split(X_cal, y3_cal, g_cal):
            m = model_fn().fit(X_cal[tr], y3_cal[tr])
            order = [list(m.classes_).index(c) for c in CLASSES3]
            oof_p3[te] = m.predict_proba(X_cal[te])[:, order]
        t_mal, cal_oof_f1 = select_far_threshold(oof_p3, y3_cal, cap=0.05)
        m_full = model_fn().fit(X_cal, y3_cal)
        order = [list(m_full.classes_).index(c) for c in CLASSES3]
        p3_chk = m_full.predict_proba(X_chk)[:, order]
        pred_argmax = np.array([CLASSES3[i] for i in p3_chk.argmax(axis=1)], dtype=object)
        pred_cal = apply_far_threshold(p3_chk, t_mal)
        return {
            "cal_oof_f1_at_cap": cal_oof_f1,
            "selected_t_mal": t_mal,
            "check_all_argmax": metrics_dict(y3_chk, pred_argmax, d_chk),
            "check_all_far_calibrated": metrics_dict(y3_chk, pred_cal, d_chk),
            "check_300_far_calibrated": metrics_dict(y3_chk[idx300], pred_cal[idx300], d_chk[idx300]),
            "bootstrap_vs_B2_all": paired_bootstrap(y3_chk, pred_cal, b2_chk_pred, g_chk),
            "bootstrap_vs_B2_300": paired_bootstrap(y3_chk[idx300], pred_cal[idx300], b2_chk_pred[idx300], g_chk[idx300]),
        }

    report = {
        "declaration": "artifacts/dev/t39_bf16_logprob/declaration.json",
        "B2_RF_all_check": metrics_dict(y3_chk, b2_chk_pred, d_chk),
        "B2_RF_check300": metrics_dict(y3_chk[idx300], b2_chk_pred[idx300], d_chk[idx300]),
        "standalone_roles_check": {},
        "multi_agent_arms": {},
        "e3_role_removal_ablations": {},
    }

    for r in ROLES:
        p6 = np.array([[role_chk[r][c]["probs"][k] for k in CLASS_CODES] for c in chk_ids])
        p3 = p6_to_p3(p6)
        pred = np.array([CLASSES3[i] for i in p3.argmax(axis=1)], dtype=object)
        report["standalone_roles_check"][r] = {k: v for k, v in metrics_dict(y3_chk, pred, d_chk).items() if k != "by_detailed_label"}

    report["multi_agent_arms"]["T39_MA_logistic"] = fit_and_eval_arbiter(
        "T39_MA_logistic", lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)), ROLES
    )
    report["multi_agent_arms"]["T39_MA_hgb"] = fit_and_eval_arbiter(
        "T39_MA_hgb", lambda: HistGradientBoostingClassifier(max_iter=100, max_depth=3, min_samples_leaf=15, random_state=39), ROLES
    )

    # E3 single-role-removal ablations (using the logistic calibrated arbiter)
    for dropped in ROLES:
        kept = tuple(r for r in ROLES if r != dropped)
        res = fit_and_eval_arbiter(f"drop_{dropped}", lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)), kept)
        report["e3_role_removal_ablations"][f"drop_{dropped}"] = {
            "macro_f1": res["check_all_far_calibrated"]["macro_f1"],
            "benign_fa": res["check_all_far_calibrated"]["benign_fa"],
            "malicious_detected": res["check_all_far_calibrated"]["malicious_detected"],
            "bootstrap_vs_B2_all": res["bootstrap_vs_B2_all"],
        }

    if has_single:
        p6_cal = np.array([[s_cal[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids])
        p6_chk = np.array([[s_chk[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids])
        p3_cal, p3_chk = p6_to_p3(p6_cal), p6_to_p3(p6_chk)
        t_mal, cal_f1 = select_far_threshold(p3_cal, y3_cal, cap=0.05)
        pred_arg = np.array([CLASSES3[i] for i in p3_chk.argmax(axis=1)], dtype=object)
        pred_cal = apply_far_threshold(p3_chk, t_mal)
        report["single_agent_T39_B3"] = {
            "cal_f1_at_cap": cal_f1,
            "selected_t_mal": t_mal,
            "check_all_argmax": metrics_dict(y3_chk, pred_arg, d_chk),
            "check_all_far_calibrated": metrics_dict(y3_chk, pred_cal, d_chk),
            "check_300_far_calibrated": metrics_dict(y3_chk[idx300], pred_cal[idx300], d_chk[idx300]),
            "bootstrap_vs_B2_all": paired_bootstrap(y3_chk, pred_cal, b2_chk_pred, g_chk),
            "bootstrap_vs_B2_300": paired_bootstrap(y3_chk[idx300], pred_cal[idx300], b2_chk_pred[idx300], g_chk[idx300]),
        }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("=== T39 SUMMARY (all 3,247 held-out check-half windows) ===")
    print("B2_RF           :", report["B2_RF_all_check"]["macro_f1"], report["B2_RF_all_check"]["benign_fa"], report["B2_RF_all_check"]["malicious_detected"])
    for k, v in report["multi_agent_arms"].items():
        m = v["check_all_far_calibrated"]
        print(f"{k:16s}:", m["macro_f1"], m["benign_fa"], m["malicious_detected"], "vs B2:", v["bootstrap_vs_B2_all"])
    if has_single:
        m = report["single_agent_T39_B3"]["check_all_far_calibrated"]
        print(f"{'T39_B3':16s}:", m["macro_f1"], m["benign_fa"], m["malicious_detected"], "vs B2:", report["single_agent_T39_B3"]["bootstrap_vs_B2_all"])


if __name__ == "__main__":
    main()
