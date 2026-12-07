"""Post-T40 supplemental audit controls (run AFTER Job 919 completes, leaving T40 report.json untouched).

Implements every control and check requested in the pre-T40 review:
1. Strict reproduction check asserting reconstructed T40 metrics match T40 report.json exactly.
2. Exact archive-order B2_RF (43 feats, 0.9104/0.9275) + 5-seed variance + FAR-calibrated B2_RF.
3. Summary-statistic-matched B2_RF_summary_matched (104 feats from the 18 allowlisted paths;
   noting LLMs also see raw sample arrays vals=[...] and individual neighbor rows).
4. FA@matched-recall curves (88%, 90%, 91%, 92% malicious recall) across all RF and LLM arms so
   operating points are compared fairly at matched recall.
5. Paired 89-relay bootstraps including compute-matching comparisons: MA_R1 vs B3, R2_solo vs B3,
   and MA_R1_R2 (Conditional Cross-Role Adjudicator) vs B3, B2_archive, and B2_summary_matched.
6. Calibration-shift diagnostics (explicitly noting fit-vs-check relay-population confounding):
   F2 vs check FAR and trigger rate, plus entropy/margin shifts.
7. Full cost accounting: model calls/window, median prompt tokens per task and expected prompt
   tokens/window per arm (parsed from task logs), pure training GPU-hours, total train+eval
   GPU-hours, and post-train eval+60gen seconds per check window.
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
from scripts.t39_complementarity_diag import bootstrap_fa_diff_at_matched_recall, eval_rf_control, fa_at_matched_recall  # noqa: E402
from scripts.t40_score import (  # noqa: E402
    CLS_TO_INT,
    apply_far_threshold_int,
    combine_r1_r2,
    load_jsonl,
    make_r1_arbiter,
    metrics_dict,
    p6_to_p3,
    paired_bootstrap,
    select_far_threshold,
    select_r2_policy,
    stack_features,
)
from scripts.t40_views import (  # noqa: E402
    CLASS_CODES,
    build_r2_judge_messages,
    build_single_agent_messages,
    build_specialist_messages,
)
from scripts.train_analysis import scoring_side  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402


def mean_entropy(p):
    p = np.clip(p, 1e-12, 1.0)
    return round(float(-(p * np.log(p)).sum(axis=1).mean()), 5)


def mean_margin(p):
    sp = np.sort(p, axis=1)
    return round(float((sp[:, -1] - sp[:, -2]).mean()), 5)


def compute_exact_prompt_tokens(cases_list, role_oof, model_id="Qwen/Qwen3.5-9B"):
    """Deterministically compute exact median and max prompt tokens via the model tokenizer (no log-file dependency)."""
    tok = AutoTokenizer.from_pretrained(model_id)

    def enc_len(msgs):
        txt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        return len(tok.encode(txt, add_special_tokens=False))

    out = {}
    for r in ROLES:
        lens = [enc_len(build_specialist_messages(c, r)[1]) for c in cases_list]
        out[r] = {"med_tok": int(np.median(lens)), "max_tok": int(max(lens))}
    sa_lens = [enc_len(build_single_agent_messages(c)[1]) for c in cases_list]
    out["full_single_agent"] = {"med_tok": int(np.median(sa_lens)), "max_tok": int(max(sa_lens))}
    r2_lens = []
    for c in cases_list:
        r1p = {r: role_oof[r][c.case_id]["probs"] for r in ROLES}
        r2_lens.append(enc_len(build_r2_judge_messages(c, r1_probs_by_role=r1p)[1]))
    out["full_r2_judge"] = {"med_tok": int(np.median(r2_lens)), "max_tok": int(max(r2_lens))}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--t40-run-dir", type=Path, required=True)
    ap.add_argument("--t40-report", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--check300", type=Path, default=ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json")
    ap.add_argument("--cal-fold", type=int, default=2)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    t40_rep = json.loads(args.t40_report.read_text(encoding="utf-8"))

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
    # Verify Stage 1 relay-grouping integrity against scoring_side relay IDs (every fit relay in exactly 1 fold, disjoint from check)
    fit_relays_ss = {relays[c] for c in fit_ids}
    chk_relays_ss = {relays[c] for c in chk_ids}
    assert fit_relays_ss.isdisjoint(chk_relays_ss), "Relay overlap between fit and check!"
    assert set(relay_fold.keys()) == fit_relays_ss, "fit_folds.json keys do not match scoring_side fit relays!"
    for c in fit_ids:
        assert role_oof["link"][c]["relay"] == relays[c], f"OOF relay mismatch for {c}"
    check300_set = set(json.loads(args.check300.read_text(encoding="utf-8")))
    idx300 = np.array([cid in check300_set for cid in chk_ids])

    y_fit_arch = np.array([CLS_TO_INT[truth[c]["diagnosis"]] for c in fit_archive_ids], dtype=np.int64)
    g_fit_arch = np.array([relays[c] for c in fit_archive_ids])
    y_fit = np.array([CLS_TO_INT[role_oof["link"][c]["diagnosis"]] for c in fit_ids], dtype=np.int64)
    f_fit = np.array([relay_fold[role_oof["link"][c]["relay"]] for c in fit_ids], dtype=np.int64)
    y_chk = np.array([CLS_TO_INT[role_chk["link"][c]["diagnosis"]] for c in chk_ids], dtype=np.int64)
    d_chk = np.array([role_chk["link"][c]["detailed_label"] for c in chk_ids])
    g_chk = np.array([role_chk["link"][c]["relay"] for c in chk_ids])

    # 1. RF controls (exact archive-order B2 and summary-statistic-matched RF)
    rf_params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    X_fit_base = np.vstack([extract_features(cases_map[c]) for c in fit_archive_ids])
    X_chk_base = np.vstack([extract_features(cases_map[c]) for c in chk_ids])
    b2_base = eval_rf_control(X_fit_base, y_fit_arch, g_fit_arch, X_chk_base, y_chk, d_chk, g_chk, idx300, rf_params)

    X_fit_rich = np.vstack([extract_rich_18path_features(cases_map[c]) for c in fit_archive_ids])
    X_chk_rich = np.vstack([extract_rich_18path_features(cases_map[c]) for c in chk_ids])
    b2_rich = eval_rf_control(X_fit_rich, y_fit_arch, g_fit_arch, X_chk_rich, y_chk, d_chk, g_chk, idx300, rf_params)

    # 2. Reconstruct T40 arms and ASSERT exact reproduction against T40 report.json
    X_fit_r1 = stack_features(role_oof, fit_ids, ROLES)
    X_chk_r1 = stack_features(role_chk, chk_ids, ROLES)
    nested_p3 = np.zeros((len(fit_ids), 3), dtype=np.float64)
    for f in sorted(set(f_fit.tolist())):
        tr, te = (f_fit != f), (f_fit == f)
        nested_p3[te] = make_r1_arbiter().fit(X_fit_r1[tr], y_fit[tr]).predict_proba(X_fit_r1[te])
    t_r1, _, r1_oof_far = select_far_threshold(nested_p3, y_fit, cap=0.05)
    p3_r1_chk = make_r1_arbiter().fit(X_fit_r1, y_fit).predict_proba(X_chk_r1)
    pred_r1_arg = p3_r1_chk.argmax(axis=1)
    pred_r1_cal = apply_far_threshold_int(p3_r1_chk, t_r1)

    cal_mask = (f_fit == args.cal_fold)
    cal_ids = [cid for cid, m in zip(fit_ids, cal_mask) if m]
    y_cal = y_fit[cal_mask]
    d_cal = np.array([role_oof["link"][c]["detailed_label"] for c in cal_ids])
    p3_r1_cal = nested_p3[cal_mask]
    r2_cal_map = load_jsonl(args.t40_run_dir / "r2_cal" / "cal_probs.jsonl")
    r2_chk_map = load_jsonl(full_dir / "r2_judge" / "check_probs.jsonl")
    p3_r2_cal = p6_to_p3(np.array([[r2_cal_map[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    p3_r2_chk = p6_to_p3(np.array([[r2_chk_map[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    r2_sel = select_r2_policy(p3_r1_cal, p3_r2_cal, y_cal, cap=0.05)
    p3_collab_chk, trig_chk = combine_r1_r2(p3_r1_chk, p3_r2_chk, r2_sel["debate_margin"], r2_sel["w_r2"])
    pred_collab_arg = p3_collab_chk.argmax(axis=1)
    pred_collab_cal = apply_far_threshold_int(p3_collab_chk, r2_sel["t_mal"])

    t_r2_solo, _, r2_solo_cal_far = select_far_threshold(p3_r2_cal, y_cal, cap=0.05)
    pred_r2_solo_arg = p3_r2_chk.argmax(axis=1)
    pred_r2_solo_cal = apply_far_threshold_int(p3_r2_chk, t_r2_solo)

    b3_cal_map = load_jsonl(args.t40_run_dir / "b3_cal" / "cal_probs.jsonl")
    b3_chk_map = load_jsonl(full_dir / "single_agent" / "check_probs.jsonl")
    p3_b3_cal = p6_to_p3(np.array([[b3_cal_map[c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    p3_b3_chk = p6_to_p3(np.array([[b3_chk_map[c]["probs"][k] for k in CLASS_CODES] for c in chk_ids]))
    t_b3, _, b3_cal_far = select_far_threshold(p3_b3_cal, y_cal, cap=0.05)
    pred_b3_arg = p3_b3_chk.argmax(axis=1)
    pred_b3_cal = apply_far_threshold_int(p3_b3_chk, t_b3)

    # Strict reproduction check against T40 report.json
    repro_checks = [
        ("T40_MA_R1", metrics_dict(y_chk, pred_r1_cal, d_chk), t40_rep["T40_MA_R1_debate_off"]["check_all_far_calibrated"]),
        ("T40_MA_R1_R2", metrics_dict(y_chk, pred_collab_cal, d_chk), t40_rep["T40_MA_R1_R2_debate_on"]["check_all_far_calibrated"]),
        ("T40_R2_solo", metrics_dict(y_chk, pred_r2_solo_cal, d_chk), t40_rep["T40_R2_judge_standalone_diagnostic"]["check_all_far_calibrated"]),
        ("T40_B3", metrics_dict(y_chk, pred_b3_cal, d_chk), t40_rep["T40_B3_single_agent"]["check_all_far_calibrated"]),
    ]
    for name, got, exp in repro_checks:
        if got["macro_f1"] != exp["macro_f1"] or got["far_value"] != exp["far_value"]:
            raise AssertionError(
                f"Reproduction mismatch for {name}: reconstructed F1={got['macro_f1']} FAR={got['far_value']} "
                f"vs report.json F1={exp['macro_f1']} FAR={exp['far_value']}"
            )

    # 3. Calibration-shift diagnostics (explicitly noting population confounding between fit/F2 and check)
    m_r1_f2 = metrics_dict(y_cal, apply_far_threshold_int(p3_r1_cal, t_r1), d_cal)
    m_r1_chk = metrics_dict(y_chk, pred_r1_cal, d_chk)
    m_collab_chk = metrics_dict(y_chk, pred_collab_cal, d_chk)
    m_r2_solo_chk = metrics_dict(y_chk, pred_r2_solo_cal, d_chk)
    m_b3_chk = metrics_dict(y_chk, pred_b3_cal, d_chk)

    cal_shift = {
        "confounding_caveat": "Compares 3-epoch 59-relay fold models on fit/F2 windows against 4-epoch 88-relay full models on check windows, so model-sharpness shift is confounded with fit-vs-check relay-population shift.",
        "far_shift_cal_vs_check": {
            "T40_MA_R1_all_oof_vs_check": [r1_oof_far, m_r1_chk["far_value"]],
            "T40_MA_R1_F2_vs_check": [m_r1_f2["far_value"], m_r1_chk["far_value"]],
            "T40_MA_R1_R2_F2_vs_check": [r2_sel["cal_far"], m_collab_chk["far_value"]],
            "T40_R2_solo_F2_vs_check": [r2_solo_cal_far, m_r2_solo_chk["far_value"]],
            "T40_B3_F2_vs_check": [b3_cal_far, m_b3_chk["far_value"]],
        },
        "trigger_rate_F2_cal_vs_check": [r2_sel["cal_trigger_rate"], round(float(trig_chk.mean()), 4)],
        "r1_arbiter_entropy_oof_fit_vs_full_check": [mean_entropy(nested_p3), mean_entropy(p3_r1_chk)],
        "r1_arbiter_margin_oof_fit_vs_full_check": [mean_margin(nested_p3), mean_margin(p3_r1_chk)],
        "r2_adjudicator_entropy_cal_F2_vs_full_check": [mean_entropy(p3_r2_cal), mean_entropy(p3_r2_chk)],
        "b3_entropy_cal_F2_vs_full_check": [mean_entropy(p3_b3_cal), mean_entropy(p3_b3_chk)],
        "per_role_entropy_oof_fit_vs_full_check": {},
    }
    for r in ROLES:
        po = np.array([[role_oof[r][c]["probs"][k] for k in CLASS_CODES] for c in fit_ids])
        pc = np.array([[role_chk[r][c]["probs"][k] for k in CLASS_CODES] for c in chk_ids])
        cal_shift["per_role_entropy_oof_fit_vs_full_check"][r] = [mean_entropy(po), mean_entropy(pc)]

    # 4. Full cost accounting (pure train vs total train+eval, post-train eval+60gen s/window, exact prompt tokens)
    fit_case_objs = [cases_map[c] for c in fit_ids]
    cost = {"tasks": {}, "median_prompt_tokens": compute_exact_prompt_tokens(fit_case_objs, role_oof)}
    oof_train_s, oof_tot_s, full_r1_train_s, full_r1_tot_s, full_r1_ev_s = 0.0, 0.0, 0.0, 0.0, 0.0
    n_chk = len(chk_ids)

    for r in ROLES:
        so = json.loads((oof_dir / r / "summary.json").read_text(encoding="utf-8"))
        sf = json.loads((full_dir / r / "summary.json").read_text(encoding="utf-8"))
        tr_o = sum(float(fs["history"][-1]["elapsed_s"]) for fs in so.get("fold_summaries", {}).values() if fs.get("history"))
        tot_o = float(so["total_seconds"])
        tr_f = float(sf["history"][-1]["elapsed_s"]) if sf.get("history") else float(sf["total_seconds"])
        tot_f = float(sf["total_seconds"])
        ev_f = max(0.0, tot_f - tr_f)
        oof_train_s += tr_o
        oof_tot_s += tot_o
        full_r1_train_s += tr_f
        full_r1_tot_s += tot_f
        full_r1_ev_s += ev_f
        cost["tasks"][f"oof_{r}"] = {"pure_train_s": round(tr_o, 1), "total_train_plus_eval_s": round(tot_o, 1)}
        cost["tasks"][f"full_{r}"] = {
            "pure_train_s": round(tr_f, 1),
            "post_train_check_plus_60gen_s": round(ev_f, 1),
            "post_train_s_per_check_window": round(ev_f / n_chk, 4),
            "total_train_plus_eval_s": round(tot_f, 1),
        }

    for key, sp in [
        ("b3_cal", args.t40_run_dir / "b3_cal" / "summary.json"),
        ("r2_cal", args.t40_run_dir / "r2_cal" / "summary.json"),
        ("full_r2_judge", full_dir / "r2_judge" / "summary.json"),
        ("full_single_agent", full_dir / "single_agent" / "summary.json"),
    ]:
        s = json.loads(sp.read_text(encoding="utf-8"))
        tr_s = float(s["history"][-1]["elapsed_s"]) if s.get("history") else float(s["total_seconds"])
        tot_s = float(s["total_seconds"])
        ev_s = max(0.0, tot_s - tr_s)
        cost["tasks"][key] = {
            "pure_train_s": round(tr_s, 1),
            "post_train_eval_or_check_plus_60gen_s": round(ev_s, 1),
            "post_train_s_per_check_window": (round(ev_s / n_chk, 4) if key.startswith("full_") else None),
            "total_train_plus_eval_s": round(tot_s, 1),
        }

    trig_rate = float(trig_chk.mean())
    r1_med_sum = sum(cost["median_prompt_tokens"][r]["med_tok"] for r in ROLES)
    r2_med = cost["median_prompt_tokens"]["full_r2_judge"]["med_tok"]
    b3_med = cost["median_prompt_tokens"]["full_single_agent"]["med_tok"]
    r2_ev_s = cost["tasks"]["full_r2_judge"]["post_train_eval_or_check_plus_60gen_s"]
    b3_ev_s = cost["tasks"]["full_single_agent"]["post_train_eval_or_check_plus_60gen_s"]

    cost["arms_summary"] = {
        "T40_MA_R1": {
            "calls_per_window": 4.0,
            "expected_prompt_tokens_per_window": r1_med_sum,
            "pure_train_gpu_hours": round((oof_train_s + full_r1_train_s) / 3600.0, 2),
            "total_train_plus_eval_gpu_hours": round((oof_tot_s + full_r1_tot_s) / 3600.0, 2),
            "post_train_check_plus_60gen_s_per_window": round(full_r1_ev_s / n_chk, 4),
        },
        "T40_MA_R1_R2_adjudicator": {
            "calls_per_window": round(4.0 + trig_rate, 4),
            "expected_prompt_tokens_per_window": round(r1_med_sum + trig_rate * r2_med, 1),
            "pure_train_gpu_hours": round((oof_train_s + full_r1_train_s + cost["tasks"]["r2_cal"]["pure_train_s"] + cost["tasks"]["full_r2_judge"]["pure_train_s"]) / 3600.0, 2),
            "total_train_plus_eval_gpu_hours": round((oof_tot_s + full_r1_tot_s + cost["tasks"]["r2_cal"]["total_train_plus_eval_s"] + cost["tasks"]["full_r2_judge"]["total_train_plus_eval_s"]) / 3600.0, 2),
            "expected_post_train_check_plus_60gen_s_per_window": round((full_r1_ev_s + trig_rate * r2_ev_s) / n_chk, 4),
        },
        "T40_R2_solo_adjudicator_diagnostic": {
            "calls_per_window": 5.0,
            "expected_prompt_tokens_per_window": r1_med_sum + r2_med,
            "post_train_check_plus_60gen_s_per_window": round((full_r1_ev_s + r2_ev_s) / n_chk, 4),
        },
        "T40_B3_single_agent": {
            "calls_per_window": 1.0,
            "expected_prompt_tokens_per_window": b3_med,
            "pure_train_gpu_hours": round((cost["tasks"]["b3_cal"]["pure_train_s"] + cost["tasks"]["full_single_agent"]["pure_train_s"]) / 3600.0, 2),
            "total_train_plus_eval_gpu_hours": round((cost["tasks"]["b3_cal"]["total_train_plus_eval_s"] + cost["tasks"]["full_single_agent"]["total_train_plus_eval_s"]) / 3600.0, 2),
            "post_train_check_plus_60gen_s_per_window": round(b3_ev_s / n_chk, 4),
        },
    }

    report = {
        "reproduction_verified_against_report_json": True,
        "note": "Post-T40 supplemental controls. T40 check-half numbers are optimistic development estimates (T39 check-half informed T40's margin grid; r2_cal has indirect coupling to F2 via F0+F1 OOF specialists; 3-epoch OOF -> 4-epoch full shift).",
        "B2_RF_archive_order": {k: v for k, v in b2_base.items() if not k.startswith("_")},
        "B2_RF_summary_matched_18paths": {k: v for k, v in b2_rich.items() if not k.startswith("_")},
        "fa_at_matched_recall_check_all_3247": {
            "B2_RF_archive_order": b2_base["fa_at_matched_recall_all"],
            "B2_RF_summary_matched_18paths": b2_rich["fa_at_matched_recall_all"],
            "T40_MA_R1": fa_at_matched_recall(p3_r1_chk, y_chk),
            "T40_MA_R1_R2_adjudicator": fa_at_matched_recall(p3_collab_chk, y_chk),
            "T40_R2_solo_adjudicator": fa_at_matched_recall(p3_r2_chk, y_chk),
            "T40_B3_single_agent": fa_at_matched_recall(p3_b3_chk, y_chk),
        },
        "fa_diff_bootstrap_at_matched_recall_89relays": {
            "MA_R1_minus_B2_archive": bootstrap_fa_diff_at_matched_recall(p3_r1_chk, b2_base["_p3_chk"], y_chk, g_chk),
            "MA_R1_minus_B2_summary_matched": bootstrap_fa_diff_at_matched_recall(p3_r1_chk, b2_rich["_p3_chk"], y_chk, g_chk),
            "MA_R1_R2_minus_B2_archive": bootstrap_fa_diff_at_matched_recall(p3_collab_chk, b2_base["_p3_chk"], y_chk, g_chk),
            "MA_R1_R2_minus_B2_summary_matched": bootstrap_fa_diff_at_matched_recall(p3_collab_chk, b2_rich["_p3_chk"], y_chk, g_chk),
            "B3_minus_B2_archive": bootstrap_fa_diff_at_matched_recall(p3_b3_chk, b2_base["_p3_chk"], y_chk, g_chk),
            "B3_minus_B2_summary_matched": bootstrap_fa_diff_at_matched_recall(p3_b3_chk, b2_rich["_p3_chk"], y_chk, g_chk),
            "MA_R1_R2_minus_B3": bootstrap_fa_diff_at_matched_recall(p3_collab_chk, p3_b3_chk, y_chk, g_chk),
        },
        "paired_bootstraps_check_all_3247": {
            "MA_R1_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_r1_cal, b2_base["_pred_arg"], g_chk),
            "MA_R1_far_cal_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_r1_cal, b2_rich["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_collab_cal, b2_base["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_archive_far_cal": paired_bootstrap(y_chk, pred_collab_cal, b2_base["_pred_cal"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_collab_cal, b2_rich["_pred_arg"], g_chk),
            "MA_R1_R2_far_cal_vs_B2_summary_matched_far_cal": paired_bootstrap(y_chk, pred_collab_cal, b2_rich["_pred_cal"], g_chk),
            "MA_R1_R2_argmax_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_collab_arg, b2_rich["_pred_arg"], g_chk),
            "B3_far_cal_vs_B2_archive_argmax": paired_bootstrap(y_chk, pred_b3_cal, b2_base["_pred_arg"], g_chk),
            "B3_far_cal_vs_B2_summary_matched_argmax": paired_bootstrap(y_chk, pred_b3_cal, b2_rich["_pred_arg"], g_chk),
            "MA_R1_far_cal_vs_B3_far_cal": paired_bootstrap(y_chk, pred_r1_cal, pred_b3_cal, g_chk),
            "R2_solo_far_cal_vs_B3_far_cal": paired_bootstrap(y_chk, pred_r2_solo_cal, pred_b3_cal, g_chk),
            "R2_solo_argmax_vs_B3_argmax": paired_bootstrap(y_chk, pred_r2_solo_arg, pred_b3_arg, g_chk),
            "MA_R1_R2_far_cal_vs_B3_far_cal": paired_bootstrap(y_chk, pred_collab_cal, pred_b3_cal, g_chk),
            "MA_R1_R2_argmax_vs_B3_argmax": paired_bootstrap(y_chk, pred_collab_arg, pred_b3_arg, g_chk),
        },
        "calibration_shift_oof_to_full": cal_shift,
        "cost_accounting": cost,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print("REPRODUCTION_ASSERT_OK")
    print(json.dumps({
        "bootstraps": report["paired_bootstraps_check_all_3247"],
        "cal_shift": cal_shift,
        "cost": cost["arms_summary"],
    }, indent=2))


if __name__ == "__main__":
    main()
