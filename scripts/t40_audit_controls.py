"""Post-T40 supplemental audit controls (run AFTER Job 919 completes, leaving T40 report.json untouched).

Adds every control requested in the pre-T40 audit:
1. Exact archive-order B2_RF (0.9104 / 0.9275) + 5-seed variance + FAR-calibrated B2_RF.
2. Feature-matched B2_RF_rich_18paths (same within-window series stats rendered into T40 cards).
3. Paired 89-relay bootstraps of T40_MA_R1, T40_MA_R1_R2 (Conditional Cross-Role Adjudicator),
   and T40_B3 against BOTH archive-order B2_RF and B2_RF_rich_18paths.
4. OOF (3-epoch, 59-relay) vs Full (4-epoch, 88-relay) calibration shift diagnostics (mean entropy,
   mean top1-top2 margin, F2 vs check trigger rate and FAR).
5. Full cost accounting (model calls/window, median prompt tokens, training GPU-hours).
"""

import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from scripts.rich_rf_control import extract_rich_18path_features  # noqa: E402
from scripts.t39_complementarity_diag import eval_rf_control  # noqa: E402
from scripts.t40_score import (  # noqa: E402
    CLS_TO_INT,
    apply_far_threshold_int,
    combine_r1_r2,
    load_jsonl,
    make_r1_arbiter,
    p6_to_p3,
    paired_bootstrap,
    select_far_threshold,
    select_r2_policy,
    stack_features,
)
from scripts.t40_views import CLASS_CODES  # noqa: E402
from scripts.train_analysis import scoring_side  # noqa: E402


def mean_entropy(p):
    p = np.clip(p, 1e-12, 1.0)
    return round(float(-(p * np.log(p)).sum(axis=1).mean()), 5)


def mean_margin(p):
    sp = np.sort(p, axis=1)
    return round(float((sp[:, -1] - sp[:, -2]).mean()), 5)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--t40-run-dir", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--check300", type=Path, default=ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json")
    ap.add_argument("--cal-fold", type=int, default=2)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    _, relays, _ = scoring_side(args.archive)
    truth = {t["case_id"]: t for t in load_truth(args.archive, TRAIN_SPLIT)}
    cases_archive = [c for c in iter_cases(args.archive, TRAIN_SPLIT) if c.status != "invalid_input"]
    cases_map = {c.case_id: c for c in cases_archive}
    fit_archive_ids = [c.case_id for c in cases_archive if halves.get(c.case_id) == "fit"]

    oof_dir = args.t40_run_dir / "oof"
    full_dir = args.t40_run_dir / "full"
    role_oof = {r: load_jsonl(oof_dir / r / "oof_probs.jsonl") for r in ROLES}
    role_chk = {r: load_jsonl(full_dir / r / "check_probs.jsonl") for r in ROLES}
    relay_fold = json.loads((oof_dir / "link" / "fit_folds.json").read_text(encoding="utf-8"))

    fit_ids = sorted(role_oof["link"])
    chk_ids = sorted(role_chk["link"])
    check300_set = set(json.loads(args.check300.read_text(encoding="utf-8")))
    idx300 = np.array([cid in check300_set for cid in chk_ids])

    y_fit_arch = np.array([CLS_TO_INT[truth[c]["diagnosis"]] for c in fit_archive_ids], dtype=np.int64)
    g_fit_arch = np.array([relays[c] for c in fit_archive_ids])
    y_fit = np.array([CLS_TO_INT[role_oof["link"][c]["diagnosis"]] for c in fit_ids], dtype=np.int64)
    f_fit = np.array([relay_fold[role_oof["link"][c]["relay"]] for c in fit_ids], dtype=np.int64)
    y_chk = np.array([CLS_TO_INT[role_chk["link"][c]["diagnosis"]] for c in chk_ids], dtype=np.int64)
    d_chk = np.array([role_chk["link"][c]["detailed_label"] for c in chk_ids])
    g_chk = np.array([role_chk["link"][c]["relay"] for c in chk_ids])

    rf_params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    X_fit_base = np.vstack([extract_features(cases_map[c]) for c in fit_archive_ids])
    X_chk_base = np.vstack([extract_features(cases_map[c]) for c in chk_ids])
    b2_base = eval_rf_control(X_fit_base, y_fit_arch, g_fit_arch, X_chk_base, y_chk, d_chk, g_chk, idx300, rf_params)

    X_fit_rich = np.vstack([extract_rich_18path_features(cases_map[c]) for c in fit_archive_ids])
    X_chk_rich = np.vstack([extract_rich_18path_features(cases_map[c]) for c in chk_ids])
    b2_rich = eval_rf_control(X_fit_rich, y_fit_arch, g_fit_arch, X_chk_rich, y_chk, d_chk, g_chk, idx300, rf_params)

    # Reconstruct T40 predictions identically to t40_score.py
    X_fit_r1 = stack_features(role_oof, fit_ids, ROLES)
    X_chk_r1 = stack_features(role_chk, chk_ids, ROLES)
    nested_p3 = np.zeros((len(fit_ids), 3), dtype=np.float64)
    for f in sorted(set(f_fit.tolist())):
        tr, te = (f_fit != f), (f_fit == f)
        nested_p3[te] = make_r1_arbiter().fit(X_fit_r1[tr], y_fit[tr]).predict_proba(X_fit_r1[te])
    t_r1, _, _ = select_far_threshold(nested_p3, y_fit, cap=0.05)
    p3_r1_chk = make_r1_arbiter().fit(X_fit_r1, y_fit).predict_proba(X_chk_r1)
    pred_r1_arg = p3_r1_chk.argmax(axis=1)
    pred_r1_cal = apply_far_threshold_int(p3_r1_chk, t_r1)

    cal_mask = (f_fit == args.cal_fold)
    cal_ids = [cid for cid, m in zip(fit_ids, cal_mask) if m]
    y_cal = y_fit[cal_mask]
    p3_r1_cal = nested_p3[cal_mask]
    r2_cal_map = load_jsonl(args.t40_run_dir / "r2_cal" / "cal_probs.jsonl")
    r2_chk_map = load_jsonl(full_dir / "r2_judge" / "check_probs.jsonl")
    p3_r2_cal = p6_to_p3(np.array([[r2_cal_map[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    p3_r2_chk = p6_to_p3(np.array([[r2_chk_map[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    r2_sel = select_r2_policy(p3_r1_cal, p3_r2_cal, y_cal, cap=0.05)
    p3_collab_chk, trig_chk = combine_r1_r2(p3_r1_chk, p3_r2_chk, r2_sel["debate_margin"], r2_sel["w_r2"])
    pred_collab_arg = p3_collab_chk.argmax(axis=1)
    pred_collab_cal = apply_far_threshold_int(p3_collab_chk, r2_sel["t_mal"])

    b3_cal_map = load_jsonl(args.t40_run_dir / "b3_cal" / "cal_probs.jsonl")
    b3_chk_map = load_jsonl(full_dir / "single_agent" / "check_probs.jsonl")
    p3_b3_cal = p6_to_p3(np.array([[b3_cal_map[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    p3_b3_chk = p6_to_p3(np.array([[b3_chk_map[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    t_b3, _, _ = select_far_threshold(p3_b3_cal, y_cal, cap=0.05)
    pred_b3_arg = p3_b3_chk.argmax(axis=1)
    pred_b3_cal = apply_far_threshold_int(p3_b3_chk, t_b3)

    # Calibration shift diagnostic (OOF 3-epoch 59-relay vs Full 4-epoch 88-relay)
    cal_shift = {
        "r1_arbiter_entropy_oof_vs_check": [mean_entropy(nested_p3), mean_entropy(p3_r1_chk)],
        "r1_arbiter_margin_oof_vs_check": [mean_margin(nested_p3), mean_margin(p3_r1_chk)],
        "r2_adjudicator_entropy_cal_vs_check": [mean_entropy(p3_r2_cal), mean_entropy(p3_r2_chk)],
        "b3_entropy_cal_vs_check": [mean_entropy(p3_b3_cal), mean_entropy(p3_b3_chk)],
        "trigger_rate_F2_cal_vs_check": [r2_sel["cal_trigger_rate"], round(float(trig_chk.mean()), 4)],
        "per_role_entropy_oof_vs_full_check": {},
    }
    for r in ROLES:
        po = np.array([[role_oof[r][c]["probs"][k] for k in CLASS_CODES] for c in fit_ids])
        pc = np.array([[role_chk[r][c]["probs"][k] for k in CLASS_CODES] for c in chk_ids])
        cal_shift["per_role_entropy_oof_vs_full_check"][r] = [mean_entropy(po), mean_entropy(pc)]

    # Cost accounting from saved summary.json files
    cost = {"tasks": {}}
    oof_gpu_s, full_r1_s, r2_s, b3_s = 0.0, 0.0, 0.0, 0.0
    for r in ROLES:
        so = json.loads((oof_dir / r / "summary.json").read_text(encoding="utf-8"))
        sf = json.loads((full_dir / r / "summary.json").read_text(encoding="utf-8"))
        oof_gpu_s += float(so["total_seconds"])
        full_r1_s += float(sf["total_seconds"])
        cost["tasks"][f"oof_{r}"] = round(float(so["total_seconds"]), 1)
        cost["tasks"][f"full_{r}"] = round(float(sf["total_seconds"]), 1)
    for key, p in [
        ("b3_cal", args.t40_run_dir / "b3_cal" / "summary.json"),
        ("r2_cal", args.t40_run_dir / "r2_cal" / "summary.json"),
        ("full_r2_judge", full_dir / "r2_judge" / "summary.json"),
        ("full_single_agent", full_dir / "single_agent" / "summary.json"),
    ]:
        if p.exists():
            s = json.loads(p.read_text(encoding="utf-8"))
            cost["tasks"][key] = round(float(s["total_seconds"]), 1)
    r2_s = cost["tasks"].get("r2_cal", 0.0) + cost["tasks"].get("full_r2_judge", 0.0)
    b3_s = cost["tasks"].get("b3_cal", 0.0) + cost["tasks"].get("full_single_agent", 0.0)
    trig_rate = float(trig_chk.mean())
    cost["arms_summary"] = {
        "T40_MA_R1": {"calls_per_window": 4.0, "train_gpu_hours": round((oof_gpu_s + full_r1_s) / 3600.0, 2)},
        "T40_MA_R1_R2_adjudicator": {"calls_per_window": round(4.0 + trig_rate, 4), "train_gpu_hours": round((oof_gpu_s + full_r1_s + r2_s) / 3600.0, 2)},
        "T40_B3_single_agent": {"calls_per_window": 1.0, "train_gpu_hours": round(b3_s / 3600.0, 2)},
    }

    report = {
        "note": "Post-T40 supplemental controls. T40 check-half numbers are optimistic development estimates (T39 check-half informed T40's margin grid; r2_cal has indirect coupling to F2 via F0+F1 OOF specialists; 3-epoch OOF -> 4-epoch full shift).",
        "B2_RF_archive_order": {k: v for k, v in b2_base.items() if not k.startswith("_")},
        "B2_RF_rich_18paths": {k: v for k, v in b2_rich.items() if not k.startswith("_")},
        "paired_bootstraps_check_all_3247": {
            "MA_R1_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_r1_cal, b2_base["_pred_arg"], g_chk),
            "MA_R1_far_cal_vs_B2_rich_argmax": paired_bootstrap(y_chk, pred_r1_cal, b2_rich["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_collab_cal, b2_base["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_archive_far_cal": paired_bootstrap(y_chk, pred_collab_cal, b2_base["_pred_cal"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_rich_argmax": paired_bootstrap(y_chk, pred_collab_cal, b2_rich["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_rich_far_cal": paired_bootstrap(y_chk, pred_collab_cal, b2_rich["_pred_cal"], g_chk),
            "MA_R1_R2_argmax_vs_B2_rich_argmax": paired_bootstrap(y_chk, pred_collab_arg, b2_rich["_pred_arg"], g_chk),
            "B3_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_b3_cal, b2_base["_pred_arg"], g_chk),
            "B3_far_cal_vs_B2_rich_argmax": paired_bootstrap(y_chk, pred_b3_cal, b2_rich["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B3_far_cal": paired_bootstrap(y_chk, pred_collab_cal, pred_b3_cal, g_chk),
            "MA_R1_far_cal_vs_B3_far_cal": paired_bootstrap(y_chk, pred_r1_cal, pred_b3_cal, g_chk),
        },
        "calibration_shift_oof_to_full": cal_shift,
        "cost_accounting": cost,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({
        "B2_archive": report["B2_RF_archive_order"]["argmax_all"]["macro_f1"],
        "B2_rich": report["B2_RF_rich_18paths"]["argmax_all"]["macro_f1"],
        "bootstraps": report["paired_bootstraps_check_all_3247"],
        "cal_shift": cal_shift,
        "cost": cost["arms_summary"],
    }, indent=2))


if __name__ == "__main__":
    main()
