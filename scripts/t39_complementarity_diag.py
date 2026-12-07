"""Reproducible T39 audit controls, summary-statistic-matched RF comparator, FA@matched-recall curves + relay-clustered bootstrap, cost table & complementarity.

Addresses all post-T39 audit findings without mutating T39's original report.json:
1. Exact archive-order B2_RF (0.9104 check-all / 0.9275 check-300) + 5-seed mean/std + FAR-calibrated B2_RF.
2. Summary-statistic-matched B2_RF_summary_matched_18paths (104 features: 43 base + 61 within-window summary stats
   from the 18 allowlisted paths; note LLMs also receive raw sample arrays vals=[...] and individual neighbor rows).
3. Matched-recall FA curves (Benign FA at >=88%, >=90%, >=91%, >=92% malicious recall) for all arms + 5-seed RF
   curves + vectorized 2,000-resample 89-relay cluster bootstrap of FA differences re-selecting t_mal inside every
   resample (accounting for relay clustering of link-degradation false accusations).
4. Paired 89-relay F1 bootstraps + reproducible complementarity & margin sweep + labeled train/eval cost accounting.
"""

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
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
from scripts.rich_rf_control import extract_rich_18path_features  # noqa: E402
from scripts.t40_score import (  # noqa: E402
    CLASSES3,
    CLS_TO_INT,
    apply_far_threshold_int,
    fast_macro_f1,
    load_jsonl,
    metrics_dict,
    p6_to_p3,
    paired_bootstrap,
    select_far_threshold,
    stack_features,
)
from scripts.t39_views import CLASS_CODES  # noqa: E402
from scripts.train_analysis import scoring_side  # noqa: E402

T_GRID = np.round(np.arange(0.05, 0.991, 0.005), 4)


def fa_at_matched_recall(p3, y_int, recall_targets=(0.88, 0.90, 0.91, 0.92)):
    """Sweep t_mal in [0.05, 0.99] step 0.005; report lowest benign FA achievable at each malicious recall target."""
    ben = (y_int == 0)
    mal = (y_int == 2)
    ben_n = max(int(ben.sum()), 1)
    mal_n = max(int(mal.sum()), 1)
    pts = []
    for t in T_GRID:
        pred = apply_far_threshold_int(p3, t)
        fa = int(((pred == 2) & ben).sum())
        md = int(((pred == 2) & mal).sum())
        f1, _ = fast_macro_f1(y_int, pred)
        pts.append((float(t), md / mal_n, fa / ben_n, fa, md, f1))
    out = {}
    for target in recall_targets:
        feas = [x for x in pts if x[1] >= target - 1e-12]
        if not feas:
            out[f"rec>={int(round(100*target))}%"] = None
            continue
        # Lowest FA, then highest F1, then highest recall, then highest t_mal
        best = min(feas, key=lambda x: (x[2], -x[5], -x[1], -x[0]))
        entry = {
            "t_mal": best[0],
            "achieved_recall": f"{best[4]}/{mal_n} ({100*best[1]:.2f}%)",
            "benign_fa": f"{best[3]}/{ben_n} ({100*best[2]:.2f}%)",
            "far_value": round(best[2], 5),
            "macro_f1": round(best[5], 4),
        }
        if best[0] <= 0.05 + 1e-9:
            entry["operating_point_note"] = "argmax_ceiling_only (t_mal=0.05; rule requires P(mal)>=P(ben),P(unc))"
        out[f"rec>={int(round(100*target))}%"] = entry
    return out


def bootstrap_fa_diff_at_matched_recall(p3_a, p3_b, y_int, groups, recall_targets=(0.88, 0.90, 0.91, 0.92), n_boot=2000, seed=630):
    """Relay-clustered bootstrap of (FAR_A - FAR_B) at each recall target, re-selecting t_mal inside every resample."""
    unique = np.unique(groups)
    idx_map = [np.flatnonzero(groups == g) for g in unique]
    n_rel = len(unique)
    n_t = len(T_GRID)

    ben_rel = np.array([int((y_int[idx] == 0).sum()) for idx in idx_map], dtype=np.int64)
    mal_rel = np.array([int((y_int[idx] == 2).sum()) for idx in idx_map], dtype=np.int64)

    def precompute_rel_grid(p3):
        fa_rt = np.zeros((n_rel, n_t), dtype=np.int64)
        md_rt = np.zeros((n_rel, n_t), dtype=np.int64)
        for ti, t in enumerate(T_GRID):
            pred = apply_far_threshold_int(p3, t)
            is_mal = (pred == 2)
            for ri, idx in enumerate(idx_map):
                yi = y_int[idx]
                mi = is_mal[idx]
                fa_rt[ri, ti] = int((mi & (yi == 0)).sum())
                md_rt[ri, ti] = int((mi & (yi == 2)).sum())
        return fa_rt, md_rt

    fa_a, md_a = precompute_rel_grid(p3_a)
    fa_b, md_b = precompute_rel_grid(p3_b)

    # Full-sample point estimates
    tot_ben = int(ben_rel.sum())
    tot_mal = int(mal_rel.sum())
    fa_a_tot, md_a_tot = fa_a.sum(axis=0), md_a.sum(axis=0)
    fa_b_tot, md_b_tot = fa_b.sum(axis=0), md_b.sum(axis=0)

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_rel, size=(n_boot, n_rel))
    weights = np.zeros((n_boot, n_rel), dtype=np.float64)
    for b in range(n_boot):
        weights[b] = np.bincount(draws[b], minlength=n_rel)

    # Matrix multiplies: (n_boot, n_t)
    ben_b = weights @ ben_rel  # (n_boot,)
    mal_b = weights @ mal_rel  # (n_boot,)
    fa_a_b = weights @ fa_a    # (n_boot, n_t)
    md_a_b = weights @ md_a
    fa_b_b = weights @ fa_b
    md_b_b = weights @ md_b

    rec_a_b = md_a_b / np.maximum(mal_b[:, None], 1.0)
    far_a_b = fa_a_b / np.maximum(ben_b[:, None], 1.0)
    rec_b_b = md_b_b / np.maximum(mal_b[:, None], 1.0)
    far_b_b = fa_b_b / np.maximum(ben_b[:, None], 1.0)

    out = {}
    for target in recall_targets:
        key = f"rec>={int(round(100*target))}%"
        mask_a_pt = (md_a_tot / max(tot_mal, 1)) >= target - 1e-12
        mask_b_pt = (md_b_tot / max(tot_mal, 1)) >= target - 1e-12
        if not (mask_a_pt.any() and mask_b_pt.any()):
            out[key] = None
            continue
        pt_a = float((fa_a_tot[mask_a_pt] / max(tot_ben, 1)).min())
        pt_b = float((fa_b_tot[mask_b_pt] / max(tot_ben, 1)).min())

        feas_a = rec_a_b >= target - 1e-12
        feas_b = rec_b_b >= target - 1e-12
        both_feas = feas_a.any(axis=1) & feas_b.any(axis=1)
        if not both_feas.any():
            out[key] = None
            continue
        far_a_min = np.where(feas_a, far_a_b, np.inf).min(axis=1)[both_feas]
        far_b_min = np.where(feas_b, far_b_b, np.inf).min(axis=1)[both_feas]
        diffs = far_a_min - far_b_min  # negative means A has LOWER FA than B
        out[key] = {
            "far_diff_a_minus_b": round(pt_a - pt_b, 5),
            "ci95": [round(float(np.percentile(diffs, 2.5)), 5), round(float(np.percentile(diffs, 97.5)), 5)],
            "p_boot_a_lower_fa": round(float((diffs < 0).mean()), 4),
            "feasible_resamples": f"{int(both_feas.sum())}/{n_boot}",
        }
    return out


def eval_rf_control(X_fit, y_fit_int, g_fit, X_chk, y_chk_int, d_chk, g_chk, idx300, base_params):
    """Evaluate plain argmax, 5-seed variance (including 5-seed FA@matched-recall), and FAR-calibrated RF."""
    y_fit_str = np.array([CLASSES3[i] for i in y_fit_int], dtype=object)
    m = make_model(base_params).fit(X_fit, y_fit_str)
    order = [list(m.classes_).index(c) for c in CLASSES3]
    p3_chk = m.predict_proba(X_chk)[:, order]
    pred_arg = p3_chk.argmax(axis=1)

    oof_p3 = np.zeros((len(y_fit_int), 3), dtype=np.float64)
    for tr, te in GroupKFold(5).split(X_fit, y_fit_int, g_fit):
        mf = make_model(base_params).fit(X_fit[tr], y_fit_str[tr])
        ord_f = [list(mf.classes_).index(c) for c in CLASSES3]
        oof_p3[te] = mf.predict_proba(X_fit[te])[:, ord_f]
    t_mal, oof_f1, oof_far = select_far_threshold(oof_p3, y_fit_int, cap=0.05)
    pred_cal = apply_far_threshold_int(p3_chk, t_mal)

    seed_f1_all, seed_f1_300 = [], []
    seed_fa_curves = []
    for sd in range(630, 635):
        p = dict(base_params)
        p["random_state"] = sd
        ms = make_model(p).fit(X_fit, y_fit_str)
        os_ = [list(ms.classes_).index(c) for c in CLASSES3]
        p3_s = ms.predict_proba(X_chk)[:, os_]
        ps = p3_s.argmax(axis=1)
        seed_f1_all.append(metrics_dict(y_chk_int, ps, d_chk)["macro_f1"])
        seed_f1_300.append(metrics_dict(y_chk_int[idx300], ps[idx300], d_chk[idx300])["macro_f1"])
        seed_fa_curves.append(fa_at_matched_recall(p3_s, y_chk_int))

    # Summarize 5-seed FA@matched-recall curves
    five_seed_fa_summary = {}
    for k in ("rec>=88%", "rec>=90%", "rec>=91%", "rec>=92%"):
        vals = [c[k]["far_value"] for c in seed_fa_curves if c[k] is not None]
        if vals:
            five_seed_fa_summary[k] = {
                "feasible_seeds": f"{len(vals)}/5",
                "mean_far": round(float(np.mean(vals)), 5),
                "min_far": round(float(np.min(vals)), 5),
                "max_far": round(float(np.max(vals)), 5),
                "values": vals,
            }
        else:
            five_seed_fa_summary[k] = None

    return {
        "n_features": int(X_fit.shape[1]),
        "argmax_all": metrics_dict(y_chk_int, pred_arg, d_chk),
        "argmax_300": metrics_dict(y_chk_int[idx300], pred_arg[idx300], d_chk[idx300]),
        "far_cal_selected_t_mal": t_mal,
        "far_cal_fit_oof_f1": oof_f1,
        "far_cal_fit_oof_far": oof_far,
        "far_cal_all": metrics_dict(y_chk_int, pred_cal, d_chk),
        "far_cal_300": metrics_dict(y_chk_int[idx300], pred_cal[idx300], d_chk[idx300]),
        "fa_at_matched_recall_all": fa_at_matched_recall(p3_chk, y_chk_int),
        "five_seed_fa_at_matched_recall_all": five_seed_fa_summary,
        "five_seed_argmax_all": {"mean": round(float(np.mean(seed_f1_all)), 4), "std": round(float(np.std(seed_f1_all)), 4), "values": seed_f1_all},
        "five_seed_argmax_300": {"mean": round(float(np.mean(seed_f1_300)), 4), "std": round(float(np.std(seed_f1_300)), 4), "values": seed_f1_300},
        "_pred_arg": pred_arg,
        "_pred_cal": pred_cal,
        "_p3_chk": p3_chk,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--t39-run-dir", type=Path, required=True)
    ap.add_argument("--t39-summaries-dir", type=Path, default=ROOT / "artifacts/dev/t39_bf16_logprob/summaries")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--check300", type=Path, default=ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    _, relays, _ = scoring_side(args.archive)
    truth = {t["case_id"]: t for t in load_truth(args.archive, TRAIN_SPLIT)}
    cases_archive = [c for c in iter_cases(args.archive, TRAIN_SPLIT) if c.status != "invalid_input"]
    cases_map = {c.case_id: c for c in cases_archive}
    fit_archive_ids = [c.case_id for c in cases_archive if halves.get(c.case_id) == "fit"]

    role_cal = {r: load_jsonl(args.t39_run_dir / r / "cal_probs.jsonl") for r in ROLES}
    role_chk = {r: load_jsonl(args.t39_run_dir / r / "check_probs.jsonl") for r in ROLES}
    s_cal = load_jsonl(args.t39_run_dir / "single_agent" / "cal_probs.jsonl")
    s_chk = load_jsonl(args.t39_run_dir / "single_agent" / "check_probs.jsonl")

    cal_ids = sorted(role_cal["link"])
    chk_ids = sorted(role_chk["link"])
    check300_set = set(json.loads(args.check300.read_text(encoding="utf-8")))
    idx300 = np.array([cid in check300_set for cid in chk_ids])

    y_fit = np.array([CLS_TO_INT[truth[c]["diagnosis"]] for c in fit_archive_ids], dtype=np.int64)
    g_fit = np.array([relays[c] for c in fit_archive_ids])
    y_cal = np.array([CLS_TO_INT[role_cal["link"][c]["diagnosis"]] for c in cal_ids], dtype=np.int64)
    g_cal = np.array([role_cal["link"][c]["relay"] for c in cal_ids])
    y_chk = np.array([CLS_TO_INT[role_chk["link"][c]["diagnosis"]] for c in chk_ids], dtype=np.int64)
    d_chk = np.array([role_chk["link"][c]["detailed_label"] for c in chk_ids])
    g_chk = np.array([role_chk["link"][c]["relay"] for c in chk_ids])

    rf_params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]

    X_fit_base = np.vstack([extract_features(cases_map[c]) for c in fit_archive_ids])
    X_chk_base = np.vstack([extract_features(cases_map[c]) for c in chk_ids])
    b2_base = eval_rf_control(X_fit_base, y_fit, g_fit, X_chk_base, y_chk, d_chk, g_chk, idx300, rf_params)

    X_fit_rich = np.vstack([extract_rich_18path_features(cases_map[c]) for c in fit_archive_ids])
    X_chk_rich = np.vstack([extract_rich_18path_features(cases_map[c]) for c in chk_ids])
    b2_rich = eval_rf_control(X_fit_rich, y_fit, g_fit, X_chk_rich, y_chk, d_chk, g_chk, idx300, rf_params)

    X_cal_ma = stack_features(role_cal, cal_ids, ROLES)
    X_chk_ma = stack_features(role_chk, chk_ids, ROLES)
    oof_p3_ma = np.zeros((len(cal_ids), 3), dtype=np.float64)
    for tr, te in GroupKFold(5).split(X_cal_ma, y_cal, g_cal):
        m = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)).fit(X_cal_ma[tr], y_cal[tr])
        oof_p3_ma[te] = m.predict_proba(X_cal_ma[te])
    t_ma, _, _ = select_far_threshold(oof_p3_ma, y_cal, cap=0.05)
    m_ma = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)).fit(X_cal_ma, y_cal)
    p3_ma_chk = m_ma.predict_proba(X_chk_ma)
    pred_ma_arg = p3_ma_chk.argmax(axis=1)
    pred_ma_cal = apply_far_threshold_int(p3_ma_chk, t_ma)

    p3_b3_cal = p6_to_p3(np.array([[s_cal[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    p3_b3_chk = p6_to_p3(np.array([[s_chk[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    t_b3, _, _ = select_far_threshold(p3_b3_cal, y_cal, cap=0.05)
    pred_b3_arg = p3_b3_chk.argmax(axis=1)
    pred_b3_cal = apply_far_threshold_int(p3_b3_chk, t_b3)

    both_ok = int(((pred_ma_arg == y_chk) & (pred_b3_arg == y_chk)).sum())
    ma_only = int(((pred_ma_arg == y_chk) & (pred_b3_arg != y_chk)).sum())
    b3_only = int(((pred_ma_arg != y_chk) & (pred_b3_arg == y_chk)).sum())
    both_err = int(((pred_ma_arg != y_chk) & (pred_b3_arg != y_chk)).sum())

    sorted_p = np.sort(p3_ma_chk, axis=1)
    margin = sorted_p[:, -1] - sorted_p[:, -2]
    tot_errs = int((pred_ma_arg != y_chk).sum())
    margin_sweep = []
    for thr in (0.15, 0.25, 0.40, 0.60, 0.80):
        disp = margin < thr
        errs_caught = int(((pred_ma_arg != y_chk) & disp).sum())
        p_blend = p3_ma_chk.copy()
        p_blend[disp] = 0.5 * p3_ma_chk[disp] + 0.5 * p3_b3_chk[disp]
        mb = metrics_dict(y_chk, p_blend.argmax(axis=1), d_chk)
        margin_sweep.append({
            "margin_lt": thr,
            "disputed_count": int(disp.sum()),
            "disputed_rate": round(float(disp.mean()), 4),
            "ma_errors_caught": f"{errs_caught}/{tot_errs} ({100*errs_caught/max(tot_errs,1):.1f}%)",
            "proxy_blend_argmax_f1": mb["macro_f1"],
            "proxy_blend_benign_fa": mb["benign_fa"],
            "proxy_blend_mal_rec": mb["malicious_detected"],
        })

    cost = {"tasks": {}}
    ma_train_s, ma_total_s = 0.0, 0.0
    for task in (*ROLES, "single_agent"):
        sp = args.t39_summaries_dir / f"{task}_summary.json"
        if sp.exists():
            s = json.loads(sp.read_text(encoding="utf-8"))
            tot_s = float(s.get("total_seconds", 0.0))
            hist = s.get("history", [])
            tr_s = float(hist[-1]["elapsed_s"]) if hist else tot_s
            ev_s = max(0.0, tot_s - tr_s)
            cost["tasks"][task] = {
                "train_plus_cal_seconds": round(tr_s, 1),
                "post_train_check_plus_60gen_seconds": round(ev_s, 1),
                "total_train_plus_eval_gpu_hours": round(tot_s / 3600.0, 3),
            }
            if task in ROLES:
                ma_train_s += tr_s
                ma_total_s += tot_s
    cost["T39_MA_total_4_roles"] = {
        "calls_per_window": 4.0,
        "train_plus_cal_gpu_hours": round(ma_train_s / 3600.0, 3),
        "total_train_plus_eval_gpu_hours": round(ma_total_s / 3600.0, 3),
    }
    cost["T39_B3_single_agent"] = {
        "calls_per_window": 1.0,
        "train_plus_cal_gpu_hours": round(cost["tasks"].get("single_agent", {}).get("train_plus_cal_seconds", 0.0) / 3600.0, 3),
        "total_train_plus_eval_gpu_hours": cost["tasks"].get("single_agent", {}).get("total_train_plus_eval_gpu_hours", 0.0),
    }

    fa_boot = {
        "T39_MA_minus_B2_archive": bootstrap_fa_diff_at_matched_recall(p3_ma_chk, b2_base["_p3_chk"], y_chk, g_chk),
        "T39_MA_minus_B2_summary_matched": bootstrap_fa_diff_at_matched_recall(p3_ma_chk, b2_rich["_p3_chk"], y_chk, g_chk),
        "T39_B3_minus_B2_archive": bootstrap_fa_diff_at_matched_recall(p3_b3_chk, b2_base["_p3_chk"], y_chk, g_chk),
        "T39_B3_minus_B2_summary_matched": bootstrap_fa_diff_at_matched_recall(p3_b3_chk, b2_rich["_p3_chk"], y_chk, g_chk),
        "T39_MA_minus_T39_B3": bootstrap_fa_diff_at_matched_recall(p3_ma_chk, p3_b3_chk, y_chk, g_chk),
    }

    report = {
        "note": "Supplemental T39 audit controls: exact archive-order B2_RF (43 feats), summary-statistic-matched B2_RF_summary_matched_18paths (104 feats; LLMs also see raw vals=[...] and individual neighbor rows), FA@matched-recall curves + 5-seed RF curves + 2,000-resample relay-clustered bootstrap of FA differences (re-selecting t_mal per resample), paired F1 bootstraps, complementarity sweep, and labeled train+eval cost.",
        "B2_RF_archive_order": {k: v for k, v in b2_base.items() if not k.startswith("_")},
        "B2_RF_summary_matched_18paths": {k: v for k, v in b2_rich.items() if not k.startswith("_")},
        "fa_at_matched_recall_check_all_3247": {
            "B2_RF_archive_order": b2_base["fa_at_matched_recall_all"],
            "B2_RF_summary_matched_18paths": b2_rich["fa_at_matched_recall_all"],
            "T39_MA_logistic": fa_at_matched_recall(p3_ma_chk, y_chk),
            "T39_B3_single_agent": fa_at_matched_recall(p3_b3_chk, y_chk),
        },
        "fa_diff_bootstrap_at_matched_recall_89relays": fa_boot,
        "paired_bootstraps_check_all_3247": {
            "T39_MA_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_ma_cal, b2_base["_pred_arg"], g_chk),
            "T39_MA_argmax_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_ma_arg, b2_base["_pred_arg"], g_chk),
            "T39_MA_far_cal_vs_B2_archive_far_cal": paired_bootstrap(y_chk, pred_ma_cal, b2_base["_pred_cal"], g_chk),
            "T39_MA_far_cal_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_ma_cal, b2_rich["_pred_arg"], g_chk),
            "T39_MA_argmax_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_ma_arg, b2_rich["_pred_arg"], g_chk),
            "T39_B3_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_b3_cal, b2_base["_pred_arg"], g_chk),
            "T39_B3_argmax_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_b3_arg, b2_base["_pred_arg"], g_chk),
            "T39_B3_far_cal_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_b3_cal, b2_rich["_pred_arg"], g_chk),
            "T39_B3_argmax_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_b3_arg, b2_rich["_pred_arg"], g_chk),
            "T39_MA_far_cal_vs_T39_B3_far_cal": paired_bootstrap(y_chk, pred_ma_cal, pred_b3_cal, g_chk),
            "T39_MA_argmax_vs_T39_B3_argmax": paired_bootstrap(y_chk, pred_ma_arg, pred_b3_arg, g_chk),
        },
        "complementarity_argmax_3247": {
            "both_correct": both_ok,
            "ma_only_correct": ma_only,
            "b3_only_correct": b3_only,
            "both_incorrect": both_err,
            "margin_proxy_sweep": margin_sweep,
        },
        "cost_accounting": cost,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("=== 5-SEED RF FA@MATCHED-RECALL ===")
    print("  B2_archive        :", json.dumps(b2_base["five_seed_fa_at_matched_recall_all"]))
    print("  B2_summary_matched:", json.dumps(b2_rich["five_seed_fa_at_matched_recall_all"]))
    print("=== 89-RELAY BOOTSTRAP OF FA DIFF (A - B, negative = A lower FA; t_mal re-selected per resample) ===")
    for k, v in fa_boot.items():
        print(f"  {k:34s}: {json.dumps(v)}")


if __name__ == "__main__":
    main()
