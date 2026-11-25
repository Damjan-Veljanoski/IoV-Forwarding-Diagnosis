"""T40 scoring: B2 RF vs T40_MA_R1 (Debate OFF) vs T40_MA_R1_R2 (Debate ON) vs T40_B3 (Single-Agent).

Strictly follows artifacts/dev/t40_collab_r2/declaration.json:
- All arbiter fits, debate_margin/w_r2 selection, and FAR <= 0.05 thresholds are selected strictly
  on the 88 relay_train fit-half relays (OOF / held-out fold F2).
- Scored ONCE on all 3,247 check-half windows (89 unseen relays) and check-300.
- Uses vectorized integer confusion matrices for fast (<0.2s) 2,000-resample relay-clustered bootstraps.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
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
from scripts.t40_views import CLASS_CODES  # noqa: E402

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
CLS_TO_INT = {c: i for i, c in enumerate(CLASSES3)}
LEDGER_PENALTY = 0.1


def load_jsonl(path):
    rows = [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    return {r["case_id"]: r for r in rows}


def p6_to_p3(p6):
    p3 = np.column_stack([p6[:, 0] + p6[:, 1] + p6[:, 2], p6[:, 5], p6[:, 3] + p6[:, 4]])
    return p3 / np.clip(p3.sum(axis=1, keepdims=True), 1e-12, None)


def fast_macro_f1(y_int, p_int):
    cm = np.bincount(y_int * 3 + p_int, minlength=9).reshape(3, 3)
    tp = np.diag(cm).astype(np.float64)
    fp = cm.sum(axis=0) - tp
    fn = cm.sum(axis=1) - tp
    denom = 2.0 * tp + fp + fn
    f1 = np.where(denom > 0, 2.0 * tp / denom, 0.0)
    return float(f1.mean()), f1


def apply_far_threshold_int(p3, t_mal):
    b, u, m = p3[:, 0], p3[:, 1], p3[:, 2]
    is_mal = (m >= t_mal) & (m >= b) & (m >= u)
    is_ben = (~is_mal) & (b >= u)
    out = np.ones(len(p3), dtype=np.int64)  # 1 = insufficient_evidence
    out[is_ben] = 0
    out[is_mal] = 2
    return out


def select_far_threshold(p3_cal, y_int_cal, cap=0.05):
    ben = (y_int_cal == 0)
    ben_n = max(int(ben.sum()), 1)
    best = None  # (f1, -far, t)
    for t in np.round(np.arange(0.25, 0.851, 0.01), 2):
        pred = apply_far_threshold_int(p3_cal, t)
        far = float(((pred == 2) & ben).sum() / ben_n)
        if far <= cap + 1e-12:
            f1, _ = fast_macro_f1(y_int_cal, pred)
            key = (round(f1, 6), -round(far, 6), float(t))
            if best is None or key > best[0]:
                best = (key, float(t), round(f1, 4), round(far, 5))
    if best is None:
        return 0.85, 0.0, 1.0
    return best[1], best[2], best[3]


def combine_r1_r2(p3_r1, p3_r2, debate_margin, w_r2):
    sorted_p = np.sort(p3_r1, axis=1)
    margin = sorted_p[:, -1] - sorted_p[:, -2]
    triggered = margin < debate_margin
    out = p3_r1.copy()
    if triggered.any():
        # Calibrated linear probability blend on disputed windows
        out[triggered] = (1.0 - w_r2) * p3_r1[triggered] + w_r2 * p3_r2[triggered]
    return out, triggered


def select_r2_policy(p3_r1_cal, p3_r2_cal, y_int_cal, cap=0.05):
    ben = (y_int_cal == 0)
    ben_n = max(int(ben.sum()), 1)
    best = None
    grid_rows = []
    for dm in (0.25, 0.40, 0.60):
        for w_r2 in (0.5, 0.7, 1.0):
            p3_comb, trig = combine_r1_r2(p3_r1_cal, p3_r2_cal, dm, w_r2)
            t_mal, f1, far = select_far_threshold(p3_comb, y_int_cal, cap=cap)
            trig_rate = float(trig.mean())
            grid_rows.append({
                "debate_margin": dm, "w_r2": w_r2, "t_mal": t_mal,
                "cal_f1": f1, "cal_far": far, "cal_trigger_rate": round(trig_rate, 4),
            })
            if far <= cap + 1e-12:
                # Maximize macro-F1; ties: lower FAR, smaller debate_margin (lower cost), higher t_mal
                key = (round(f1, 6), -round(far, 6), -dm, t_mal)
                if best is None or key > best[0]:
                    best = (key, dm, w_r2, t_mal, f1, far, round(trig_rate, 4))
    assert best is not None
    return {
        "debate_margin": best[1],
        "w_r2": best[2],
        "t_mal": best[3],
        "cal_f1": best[4],
        "cal_far": best[5],
        "cal_trigger_rate": best[6],
        "grid_searched": grid_rows,
    }


def metrics_dict(y_int, pred_int, detailed):
    f1, per = fast_macro_f1(y_int, pred_int)
    ben, unc, mal = (y_int == 0), (y_int == 1), (y_int == 2)
    fa, fa_d = int(((pred_int == 2) & ben).sum()), int(ben.sum())
    md, md_d = int(((pred_int == 2) & mal).sum()), int(mal.sum())
    ua, ua_d = int(((pred_int == 2) & unc).sum()), int(unc.sum())
    pred_str = np.array([CLASSES3[i] for i in pred_int], dtype=object)
    return {
        "windows": int(len(y_int)),
        "macro_f1": round(f1, 4),
        "per_class_f1_b_i_m": [round(float(x), 4) for x in per],
        "benign_fa": f"{fa}/{fa_d} ({100*fa/max(fa_d,1):.2f}%)",
        "far_value": round(fa / max(fa_d, 1), 5),
        "malicious_detected": f"{md}/{md_d} ({100*md/max(md_d,1):.1f}%)",
        "uncertain_accused": f"{ua}/{ua_d}",
        "insufficient_outputs": int((pred_int == 1).sum()),
        "wrongful_ledger_loss_benign": round(fa * LEDGER_PENALTY, 2),
        "wrongful_ledger_loss_benign_plus_unc": round((fa + ua) * LEDGER_PENALTY, 2),
        "by_detailed_label": {lbl: dict(Counter(pred_str[detailed == lbl].tolist())) for lbl in sorted(set(detailed.tolist()))},
    }


def paired_bootstrap(y_int, pred_a, pred_b, groups, n_boot=2000, seed=630):
    unique = np.unique(groups)
    idx_map = [np.flatnonzero(groups == g) for g in unique]
    rng = np.random.default_rng(seed)
    # Precompute per-relay 3x3 confusion matrices for O(R) vectorized bootstrap!
    n_rel = len(unique)
    cm_a = np.zeros((n_rel, 3, 3), dtype=np.int64)
    cm_b = np.zeros((n_rel, 3, 3), dtype=np.int64)
    for i, idx in enumerate(idx_map):
        cm_a[i] = np.bincount(y_int[idx] * 3 + pred_a[idx], minlength=9).reshape(3, 3)
        cm_b[i] = np.bincount(y_int[idx] * 3 + pred_b[idx], minlength=9).reshape(3, 3)

    draws = rng.integers(0, n_rel, size=(n_boot, n_rel))
    # Sum confusion matrices across drawn relays using weight counts per draw
    diffs = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        w = np.bincount(draws[b], minlength=n_rel)
        ca = np.tensordot(w, cm_a, axes=1)
        cb = np.tensordot(w, cm_b, axes=1)
        tpa = np.diag(ca).astype(np.float64)
        da = 2.0 * tpa + (ca.sum(0) - tpa) + (ca.sum(1) - tpa)
        fa = np.where(da > 0, 2.0 * tpa / da, 0.0).mean()
        tpb = np.diag(cb).astype(np.float64)
        db = 2.0 * tpb + (cb.sum(0) - tpb) + (cb.sum(1) - tpb)
        fb = np.where(db > 0, 2.0 * tpb / db, 0.0).mean()
        diffs[b] = fa - fb

    pt_a, _ = fast_macro_f1(y_int, pred_a)
    pt_b, _ = fast_macro_f1(y_int, pred_b)
    return {
        "diff": round(pt_a - pt_b, 4),
        "ci95": [round(float(np.percentile(diffs, 2.5)), 4), round(float(np.percentile(diffs, 97.5)), 4)],
        "p_boot_gt_0": round(float((diffs > 0).mean()), 4),
    }


def stack_features(data_by_role, ids, roles_used):
    blocks = []
    for r in roles_used:
        p = np.array([[data_by_role[r][c]["probs"][k] for k in CLASS_CODES] for c in ids], dtype=float)
        p = p / np.clip(p.sum(axis=1, keepdims=True), 1e-12, None)
        lp = np.log(np.clip(p, 1e-6, 1.0))
        blocks.append(np.hstack([p, lp]))
    return np.hstack(blocks)


def make_r1_arbiter():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--check300", type=Path, default=ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json")
    ap.add_argument("--cal-fold", type=int, default=2)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    oof_dir = args.run_dir / "oof"
    full_dir = args.run_dir / "full"

    role_oof = {r: load_jsonl(oof_dir / r / "oof_probs.jsonl") for r in ROLES}
    role_chk = {r: load_jsonl(full_dir / r / "check_probs.jsonl") for r in ROLES}
    relay_fold = json.loads((oof_dir / "link" / "fit_folds.json").read_text(encoding="utf-8"))

    fit_ids = sorted(role_oof["link"])
    chk_ids = sorted(role_chk["link"])
    check300_set = set(json.loads(args.check300.read_text(encoding="utf-8")))
    idx300 = np.array([cid in check300_set for cid in chk_ids])

    y_fit = np.array([CLS_TO_INT[role_oof["link"][c]["diagnosis"]] for c in fit_ids], dtype=np.int64)
    g_fit = np.array([role_oof["link"][c]["relay"] for c in fit_ids])
    f_fit = np.array([relay_fold[role_oof["link"][c]["relay"]] for c in fit_ids], dtype=np.int64)

    y_chk = np.array([CLS_TO_INT[role_chk["link"][c]["diagnosis"]] for c in chk_ids], dtype=np.int64)
    d_chk = np.array([role_chk["link"][c]["detailed_label"] for c in chk_ids])
    g_chk = np.array([role_chk["link"][c]["relay"] for c in chk_ids])

    # 1. Fit reference B2 Random Forest on ALL 88 fit-half relays
    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t for t in load_truth(args.archive, TRAIN_SPLIT)}
    cases = {c.case_id: c for c in iter_cases(args.archive, TRAIN_SPLIT) if c.status != "invalid_input"}
    rf_params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    b2_model = make_model(rf_params).fit(
        np.vstack([extract_features(cases[c]) for c in fit_ids]),
        [truth[c]["diagnosis"] for c in fit_ids],
    )
    b2_chk_int = np.array([CLS_TO_INT[x] for x in b2_model.predict(np.vstack([extract_features(cases[c]) for c in chk_ids]))], dtype=np.int64)

    # 2. Fit Round-1 Linear Arbiter (T40_MA_R1) on all 3,061 OOF windows + nested 3-fold relay CV for t_mal_R1
    def eval_r1_subset(roles_used):
        X_fit = stack_features(role_oof, fit_ids, roles_used)
        X_chk = stack_features(role_chk, chk_ids, roles_used)
        nested_p3 = np.zeros((len(fit_ids), 3), dtype=np.float64)
        for f in sorted(set(f_fit.tolist())):
            tr, te = (f_fit != f), (f_fit == f)
            m = make_r1_arbiter().fit(X_fit[tr], y_fit[tr])
            nested_p3[te] = m.predict_proba(X_fit[te])
        t_mal, nested_f1, nested_far = select_far_threshold(nested_p3, y_fit, cap=0.05)
        m_full = make_r1_arbiter().fit(X_fit, y_fit)
        p3_chk = m_full.predict_proba(X_chk)
        pred_arg = p3_chk.argmax(axis=1)
        pred_cal = apply_far_threshold_int(p3_chk, t_mal)
        return {
            "nested_p3": nested_p3,
            "p3_chk": p3_chk,
            "pred_arg": pred_arg,
            "pred_cal": pred_cal,
            "t_mal": t_mal,
            "nested_oof_f1": nested_f1,
            "nested_oof_far": nested_far,
        }

    r1_all = eval_r1_subset(ROLES)

    # 3. Round-2 Collaborative Debate Judge (T40_MA_R1_R2)
    r2_cal_map = load_jsonl(args.run_dir / "r2_cal" / "cal_probs.jsonl")
    r2_chk_map = load_jsonl(full_dir / "r2_judge" / "check_probs.jsonl")
    cal_mask = (f_fit == args.cal_fold)
    cal_ids = [cid for cid, m in zip(fit_ids, cal_mask) if m]
    y_cal = y_fit[cal_mask]
    # Strictly nested R1 arbiter probabilities on fold F2 (fitted on F0+F1 only!)
    p3_r1_cal = r1_all["nested_p3"][cal_mask]
    p3_r2_cal = p6_to_p3(np.array([[r2_cal_map[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    r2_sel = select_r2_policy(p3_r1_cal, p3_r2_cal, y_cal, cap=0.05)

    p3_r2_chk = p6_to_p3(np.array([[r2_chk_map[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    p3_collab_chk, trig_chk = combine_r1_r2(r1_all["p3_chk"], p3_r2_chk, r2_sel["debate_margin"], r2_sel["w_r2"])
    pred_collab_arg = p3_collab_chk.argmax(axis=1)
    pred_collab_cal = apply_far_threshold_int(p3_collab_chk, r2_sel["t_mal"])
    # Also evaluate standalone R2_judge (100% R2) for diagnostic transparency
    t_r2_solo, r2_solo_cal_f1, _ = select_far_threshold(p3_r2_cal, y_cal, cap=0.05)
    pred_r2_solo_cal = apply_far_threshold_int(p3_r2_chk, t_r2_solo)
    pred_r2_solo_arg = p3_r2_chk.argmax(axis=1)

    # E6 Debate repaired / spoiled counts on triggered check windows
    r1_ok = (r1_all["pred_cal"] == y_chk)
    r2_ok = (pred_collab_cal == y_chk)
    e6_repaired = int((trig_chk & (~r1_ok) & r2_ok).sum())
    e6_spoiled = int((trig_chk & r1_ok & (~r2_ok)).sum())

    # 4. Matched Single-Agent (T40_B3) trained on all 88 fit relays, calibrated on F2
    b3_cal_map = load_jsonl(args.run_dir / "b3_cal" / "cal_probs.jsonl")
    b3_chk_map = load_jsonl(full_dir / "single_agent" / "check_probs.jsonl")
    p3_b3_cal = p6_to_p3(np.array([[b3_cal_map[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    p3_b3_chk = p6_to_p3(np.array([[b3_chk_map[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    t_b3, b3_cal_f1, b3_cal_far = select_far_threshold(p3_b3_cal, y_cal, cap=0.05)
    pred_b3_arg = p3_b3_chk.argmax(axis=1)
    pred_b3_cal = apply_far_threshold_int(p3_b3_chk, t_b3)

    # 5. Collect E4 exact 1e-6 live generation fidelity summaries across all 6 final models
    e4_citations = {}
    for task in (*ROLES, "r2_judge", "single_agent"):
        sp = full_dir / task / "summary.json"
        if sp.exists():
            s = json.loads(sp.read_text(encoding="utf-8"))
            e4_citations[task] = s.get("generation_fidelity_check_1e6", {})

    # 6. E3 role-removal ablations (on Round-1 linear arbiter)
    e3 = {}
    for dropped in ROLES:
        kept = tuple(r for r in ROLES if r != dropped)
        sub = eval_r1_subset(kept)
        m = metrics_dict(y_chk, sub["pred_cal"], d_chk)
        e3[f"drop_{dropped}"] = {
            "macro_f1": m["macro_f1"],
            "benign_fa": m["benign_fa"],
            "malicious_detected": m["malicious_detected"],
            "uncertain_accused": m["uncertain_accused"],
            "bootstrap_vs_B2_all": paired_bootstrap(y_chk, sub["pred_cal"], b2_chk_int, g_chk),
        }

    # 7. Standalone specialist check metrics
    standalone = {}
    for r in ROLES:
        p3 = p6_to_p3(np.array([[role_chk[r][c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
        m = metrics_dict(y_chk, p3.argmax(axis=1), d_chk)
        standalone[r] = {k: v for k, v in m.items() if k != "by_detailed_label"}

    report = {
        "declaration": "artifacts/dev/t40_collab_r2/declaration.json",
        "B2_RF_all_check": metrics_dict(y_chk, b2_chk_int, d_chk),
        "B2_RF_check300": metrics_dict(y_chk[idx300], b2_chk_int[idx300], d_chk[idx300]),
        "standalone_roles_check": standalone,
        "T40_MA_R1_debate_off": {
            "fit_nested_oof_f1": r1_all["nested_oof_f1"],
            "fit_nested_oof_far": r1_all["nested_oof_far"],
            "selected_t_mal": r1_all["t_mal"],
            "check_all_argmax": metrics_dict(y_chk, r1_all["pred_arg"], d_chk),
            "check_all_far_calibrated": metrics_dict(y_chk, r1_all["pred_cal"], d_chk),
            "check_300_far_calibrated": metrics_dict(y_chk[idx300], r1_all["pred_cal"][idx300], d_chk[idx300]),
            "bootstrap_vs_B2_all_far_cal": paired_bootstrap(y_chk, r1_all["pred_cal"], b2_chk_int, g_chk),
            "bootstrap_vs_B2_all_argmax": paired_bootstrap(y_chk, r1_all["pred_arg"], b2_chk_int, g_chk),
        },
        "T40_MA_R1_R2_debate_on": {
            "cal_selection": r2_sel,
            "check_trigger_count": int(trig_chk.sum()),
            "check_trigger_rate": round(float(trig_chk.mean()), 4),
            "check_all_argmax": metrics_dict(y_chk, pred_collab_arg, d_chk),
            "check_all_far_calibrated": metrics_dict(y_chk, pred_collab_cal, d_chk),
            "check_300_far_calibrated": metrics_dict(y_chk[idx300], pred_collab_cal[idx300], d_chk[idx300]),
            "bootstrap_vs_B2_all_far_cal": paired_bootstrap(y_chk, pred_collab_cal, b2_chk_int, g_chk),
            "bootstrap_vs_B2_all_argmax": paired_bootstrap(y_chk, pred_collab_arg, b2_chk_int, g_chk),
            "bootstrap_vs_B2_300_far_cal": paired_bootstrap(y_chk[idx300], pred_collab_cal[idx300], b2_chk_int[idx300], g_chk[idx300]),
            "bootstrap_vs_T40_B3_all_far_cal": paired_bootstrap(y_chk, pred_collab_cal, pred_b3_cal, g_chk),
            "bootstrap_vs_T40_B3_all_argmax": paired_bootstrap(y_chk, pred_collab_arg, pred_b3_arg, g_chk),
        },
        "T40_R2_judge_standalone_diagnostic": {
            "selected_t_mal": t_r2_solo,
            "cal_f1": r2_solo_cal_f1,
            "check_all_argmax": metrics_dict(y_chk, pred_r2_solo_arg, d_chk),
            "check_all_far_calibrated": metrics_dict(y_chk, pred_r2_solo_cal, d_chk),
            "bootstrap_vs_B2_all_far_cal": paired_bootstrap(y_chk, pred_r2_solo_cal, b2_chk_int, g_chk),
        },
        "T40_B3_single_agent": {
            "cal_f1": b3_cal_f1,
            "cal_far": b3_cal_far,
            "selected_t_mal": t_b3,
            "check_all_argmax": metrics_dict(y_chk, pred_b3_arg, d_chk),
            "check_all_far_calibrated": metrics_dict(y_chk, pred_b3_cal, d_chk),
            "check_300_far_calibrated": metrics_dict(y_chk[idx300], pred_b3_cal[idx300], d_chk[idx300]),
            "bootstrap_vs_B2_all_far_cal": paired_bootstrap(y_chk, pred_b3_cal, b2_chk_int, g_chk),
            "bootstrap_vs_B2_all_argmax": paired_bootstrap(y_chk, pred_b3_arg, b2_chk_int, g_chk),
            "bootstrap_vs_B2_300_far_cal": paired_bootstrap(y_chk[idx300], pred_b3_cal[idx300], b2_chk_int[idx300], g_chk[idx300]),
        },
        "e6_debate_on_vs_off": {
            "triggered_windows": int(trig_chk.sum()),
            "trigger_rate": round(float(trig_chk.mean()), 4),
            "repaired_by_r2": e6_repaired,
            "spoiled_by_r2": e6_spoiled,
            "net_gain_cases": e6_repaired - e6_spoiled,
            "bootstrap_R1R2_minus_R1_far_cal": paired_bootstrap(y_chk, pred_collab_cal, r1_all["pred_cal"], g_chk),
            "bootstrap_R1R2_minus_R1_argmax": paired_bootstrap(y_chk, pred_collab_arg, r1_all["pred_arg"], g_chk),
        },
        "e3_role_removal_ablations": e3,
        "e4_exact_1e6_citations": e4_citations,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")

    print("=== T40 SUMMARY (all 3,247 held-out check-half windows, 88 fit -> 89 check relays) ===")
    b2m = report["B2_RF_all_check"]
    print(f"B2_RF           : F1={b2m['macro_f1']} FA={b2m['benign_fa']} MalRec={b2m['malicious_detected']}")
    for label, sec in [
        ("T40_MA_R1 (OFF)", report["T40_MA_R1_debate_off"]),
        ("T40_MA_R1_R2   ", report["T40_MA_R1_R2_debate_on"]),
        ("T40_B3 (Single)", report["T40_B3_single_agent"]),
    ]:
        mc = sec["check_all_far_calibrated"]
        ma = sec["check_all_argmax"]
        print(f"{label}: FAR-cal F1={mc['macro_f1']} FA={mc['benign_fa']} MalRec={mc['malicious_detected']} vsB2={sec['bootstrap_vs_B2_all_far_cal']} | Argmax F1={ma['macro_f1']} FA={ma['benign_fa']}")
    print("E6 Debate ON-OFF:", report["e6_debate_on_vs_off"])
    print("T40_MA_R1_R2 vs T40_B3 (FAR-cal):", report["T40_MA_R1_R2_debate_on"]["bootstrap_vs_T40_B3_all_far_cal"])
    print("E4 1e-6 Citations:", json.dumps(e4_citations))


if __name__ == "__main__":
    main()
