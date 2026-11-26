"""T41 Stage 2 (CPU, relay_train ONLY): Fit arbiters, B3 recalibrator, and RF comparators, then freeze hashes.

STRICT DATA BOUNDARY:
- Reads ONLY relay_train via split_manifest.json and the trained adapters/Cal_R outputs from Stage 1.
- NEVER opens relay_validation or any test split.
- Fits:
  1. T41_MA_R1 cross-role logistic arbiter on 35 untouched Cal_R relays (4 roles x [p6, log p6] = 48 feats).
  2. T41_B3_recalibrated logistic layer on the IDENTICAL 35 Cal_R relays (single_agent [p6, log p6] = 12 feats).
  3. E3 leave-one-role-out logistic arbiters on the IDENTICAL 35 Cal_R relays.
  4. Exact archive-order B2_RF_142 (43 feats), B2_RF_summary_matched_142 (104 feats),
     B2_RF_177 (43 feats), and B2_RF_summary_matched_177 (104 feats).
- Computes Cal_R-selected t_mal (5-fold relay-grouped nested CV over the 35 Cal_R relays) purely for
  shift transparency alongside Validation Pass 2's headline validation-selected t_mal.
- Saves every fitted model via joblib and writes frozen_candidate_manifest.json containing exact
  SHA-256 hashes of EVERY LoRA adapter file and EVERY fitted model file, ready to be logged before
  launching the separate Validation Pass 2 scoring job.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import joblib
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
from scripts.strong_rf_control import (  # noqa: E402
    FINAL_ENSEMBLE_SEEDS,
    SCREEN_SEEDS,
    STRONG_RF_GRID,
    SeedAveragedRF,
    extract_full_parity_220_features,
    tune_strong_rf_on_cal,
)
from scripts.t41_views import CLASS_CODES  # noqa: E402
from scripts.train_analysis import scoring_side  # noqa: E402

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
CLS_TO_INT = {c: i for i, c in enumerate(CLASSES3)}
DEFAULT_MANIFEST = ROOT / "artifacts/dev/t41_final_142_35/split_manifest.json"


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_lines(items):
    return hashlib.sha256(("\n".join(items) + "\n").encode("utf-8")).hexdigest()


def hash_directory(dir_path):
    dir_path = Path(dir_path)
    files = sorted(p for p in dir_path.rglob("*") if p.is_file())
    if not files:
        raise RuntimeError(f"Empty directory: {dir_path}")
    file_hashes = {p.relative_to(dir_path).as_posix(): sha256_file(p) for p in files}
    combined = hashlib.sha256(
        json.dumps(file_hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return file_hashes, combined


def load_jsonl_map(path):
    rows = [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    return {r["case_id"]: r for r in rows}


def p6_to_p3(p6):
    p3 = np.column_stack([p6[:, 0] + p6[:, 1] + p6[:, 2], p6[:, 5], p6[:, 3] + p6[:, 4]])
    return p3 / np.clip(p3.sum(axis=1, keepdims=True), 1e-12, None)


def stack_prob_logprob(data_by_task, ids, tasks_used):
    blocks = []
    for t in tasks_used:
        p = np.array([[data_by_task[t][c]["probs"][k] for k in CLASS_CODES] for c in ids], dtype=np.float64)
        p = p / np.clip(p.sum(axis=1, keepdims=True), 1e-12, None)
        lp = np.log(np.clip(p, 1e-6, 1.0))
        blocks.append(np.hstack([p, lp]))
    return np.hstack(blocks)


def make_logistic_recalibrator():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000))


def fast_macro_f1(y_int, p_int):
    cm = np.bincount(y_int * 3 + p_int, minlength=9).reshape(3, 3)
    tp = np.diag(cm).astype(np.float64)
    fp = cm.sum(axis=0) - tp
    fn = cm.sum(axis=1) - tp
    denom = 2.0 * tp + fp + fn
    f1 = np.where(denom > 0, 2.0 * tp / np.maximum(denom, 1.0), 0.0)
    return float(f1.mean()), f1


def apply_far_threshold_int(p3, t_mal):
    b, u, m = p3[:, 0], p3[:, 1], p3[:, 2]
    is_mal = (m >= t_mal) & (m >= b) & (m >= u)
    is_ben = (~is_mal) & (b >= u)
    out = np.ones(len(p3), dtype=np.int64)
    out[is_ben] = 0
    out[is_mal] = 2
    return out


def select_far_threshold_exact(p3, y_int, cap=0.05):
    """Exact declared selection rule on t_mal in [0.25, 0.85] step 0.01.

    Objective: maximize 3-class macro-F1 subject to benign FAR <= cap.
    Tie-breaks: lower benign FAR, higher malicious recall, higher t_mal.
    Fallback if infeasible: lowest FAR, then higher macro-F1, higher malicious recall, higher t_mal (cap_unmet=True).
    """
    ben = (y_int == 0)
    mal = (y_int == 2)
    ben_n = max(int(ben.sum()), 1)
    mal_n = max(int(mal.sum()), 1)

    feasible = []
    infeasible = []
    for t in np.round(np.arange(0.25, 0.851, 0.01), 2):
        pred = apply_far_threshold_int(p3, t)
        far = float(((pred == 2) & ben).sum() / ben_n)
        mal_rec = float(((pred == 2) & mal).sum() / mal_n)
        f1, _ = fast_macro_f1(y_int, pred)
        rec = {
            "t_mal": float(t),
            "macro_f1": round(f1, 4),
            "far": round(far, 5),
            "mal_rec": round(mal_rec, 5),
            "_f1": f1,
            "_far": far,
            "_mal_rec": mal_rec,
        }
        if far <= cap + 1e-12:
            feasible.append(rec)
        else:
            infeasible.append(rec)

    if feasible:
        best = max(feasible, key=lambda r: (round(r["_f1"], 6), -round(r["_far"], 6), round(r["_mal_rec"], 6), r["t_mal"]))
        cap_unmet = False
    else:
        best = max(infeasible, key=lambda r: (-round(r["_far"], 6), round(r["_f1"], 6), round(r["_mal_rec"], 6), r["t_mal"]))
        cap_unmet = True

    return {
        "t_mal": best["t_mal"],
        "macro_f1": best["macro_f1"],
        "far": best["far"],
        "mal_rec": best["mal_rec"],
        "cap_unmet": cap_unmet,
    }


def git_head_sha():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def nested_cal_threshold(X_cal, y_cal, g_cal, cap=0.05):
    oof = np.zeros((len(y_cal), 3), dtype=np.float64)
    for tr, te in GroupKFold(5).split(X_cal, y_cal, g_cal):
        m = make_logistic_recalibrator().fit(X_cal[tr], y_cal[tr])
        oof[te] = m.predict_proba(X_cal[te])
    return select_far_threshold_exact(oof, y_cal, cap=cap)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", type=Path, required=True, help="Directory holding trained task subdirs (link, congestion, mobility, witness, single_agent)")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--output-manifest", type=Path, default=None, help="Defaults to <run-dir>/frozen_candidate_manifest.json")
    args = ap.parse_args()

    out_manifest = args.output_manifest or (args.run_dir / "frozen_candidate_manifest.json")
    fitted_dir = args.run_dir / "fitted_models"
    fitted_dir.mkdir(parents=True, exist_ok=True)

    # 1. Verify committed split manifest strictly on relay_train
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    assert manifest["source_partition"] == TRAIN_SPLIT
    assert sha256_lines(manifest["train_relays"]) == manifest["train_relays_sha256"]
    assert sha256_lines(manifest["cal_relays"]) == manifest["cal_relays_sha256"]
    assert sha256_lines(manifest["train_case_ids_archive"]) == manifest["train_case_ids_archive_sha256"]
    assert sha256_lines(manifest["cal_case_ids_archive"]) == manifest["cal_case_ids_archive_sha256"]
    train_ids = manifest["train_case_ids_archive"]
    cal_ids = manifest["cal_case_ids_archive"]

    _, relays, _ = scoring_side(args.archive)
    truth = {t["case_id"]: t for t in load_truth(args.archive, TRAIN_SPLIT)}
    cases_archive = [c for c in iter_cases(args.archive, TRAIN_SPLIT) if c.status != "invalid_input"]
    cases_map = {c.case_id: c for c in cases_archive}
    all_train_ids_archive = [c.case_id for c in cases_archive]
    assert set(train_ids).isdisjoint(set(cal_ids))
    assert len(train_ids) + len(cal_ids) == len(all_train_ids_archive)

    # 2. Verify all 5 trained adapters and Cal_R probability files on disk
    all_tasks = (*ROLES, "single_agent")
    cal_probs = {}
    adapter_records = {}
    train_cost = {"tasks": {}}
    seeds_seen = set()
    model_ids_seen = set()

    for task in all_tasks:
        tdir = args.run_dir / task
        summary = json.loads((tdir / "summary.json").read_text(encoding="utf-8"))
        assert summary["manifest_id"] == manifest["manifest_id"], f"Manifest mismatch in {task}"
        seeds_seen.add(summary["seed"])
        model_ids_seen.add(summary["model_id"])

        files_sha, comb_sha = hash_directory(tdir / "adapter")
        assert comb_sha == summary["adapter_sha256"], f"Adapter SHA mismatch on disk for {task}!"
        cp_sha = sha256_file(tdir / "cal_probs.jsonl")
        assert cp_sha == summary["cal_probs_sha256"], f"cal_probs SHA mismatch on disk for {task}!"

        rows = load_jsonl_map(tdir / "cal_probs.jsonl")
        assert set(rows.keys()) == set(cal_ids), f"Cal_R case IDs mismatch in {task}!"
        cal_probs[task] = rows
        adapter_records[task] = {
            "relative_dir": f"{task}/adapter",
            "adapter_sha256": comb_sha,
            "adapter_files_sha256": files_sha,
            "cal_probs_sha256": cp_sha,
            "cal_metrics_standalone": summary["cal_metrics_standalone"],
            "cal_generation_fidelity_1e6": summary["cal_generation_fidelity_1e6"],
            "train_med_prompt_tokens": summary["train_med_prompt_tokens"],
            "cal_med_prompt_tokens": summary["cal_med_prompt_tokens"],
        }
        train_cost["tasks"][task] = {
            "pure_train_seconds": summary["pure_train_seconds"],
            "cal_forward_eval_seconds": summary["cal_forward_eval_seconds"],
            "cal_gen_check_seconds": summary["cal_gen_check_seconds"],
            "total_seconds": summary["total_seconds"],
        }

    assert len(seeds_seen) == 1, f"Inconsistent seeds across tasks: {seeds_seen}"
    assert len(model_ids_seen) == 1, f"Inconsistent model_ids across tasks: {model_ids_seen}"
    seed = next(iter(seeds_seen))
    model_id = next(iter(model_ids_seen))

    train_cost["T41_MA_R1_4_roles_pure_train_gpu_hours"] = round(
        sum(train_cost["tasks"][r]["pure_train_seconds"] for r in ROLES) / 3600.0, 3
    )
    train_cost["T41_MA_R1_4_roles_total_train_plus_cal_gpu_hours"] = round(
        sum(train_cost["tasks"][r]["total_seconds"] for r in ROLES) / 3600.0, 3
    )
    train_cost["T41_B3_single_agent_pure_train_gpu_hours"] = round(
        train_cost["tasks"]["single_agent"]["pure_train_seconds"] / 3600.0, 3
    )
    train_cost["T41_B3_single_agent_total_train_plus_cal_gpu_hours"] = round(
        train_cost["tasks"]["single_agent"]["total_seconds"] / 3600.0, 3
    )

    y_cal = np.array([CLS_TO_INT[truth[c]["diagnosis"]] for c in cal_ids], dtype=np.int64)
    g_cal = np.array([relays[c] for c in cal_ids])

    fitted_records = {}
    cal_selected_thresholds = {}

    def save_fitted(name, obj, extra_meta=None):
        path = fitted_dir / f"{name}.joblib"
        tmp = fitted_dir / f"{name}.joblib.tmp"
        joblib.dump(obj, tmp)
        tmp.replace(path)
        rec = {"relative_path": f"fitted_models/{name}.joblib", "sha256": sha256_file(path)}
        if extra_meta:
            rec.update(extra_meta)
        fitted_records[name] = rec

    # 3. Fit T41_MA_R1 logistic arbiter on all 35 Cal_R relays
    X_cal_ma = stack_prob_logprob(cal_probs, cal_ids, ROLES)
    ma_arbiter = make_logistic_recalibrator().fit(X_cal_ma, y_cal)
    save_fitted("T41_MA_R1_arbiter", ma_arbiter, {"roles": list(ROLES), "n_features": int(X_cal_ma.shape[1]), "n_cal_windows": len(cal_ids)})
    cal_selected_thresholds["T41_MA_R1"] = nested_cal_threshold(X_cal_ma, y_cal, g_cal, cap=0.05)

    # 4. Fit symmetric T41_B3 logistic recalibrator on the IDENTICAL 35 Cal_R relays
    X_cal_b3 = stack_prob_logprob(cal_probs, cal_ids, ("single_agent",))
    b3_recal = make_logistic_recalibrator().fit(X_cal_b3, y_cal)
    save_fitted("T41_B3_recalibrator", b3_recal, {"tasks": ["single_agent"], "n_features": int(X_cal_b3.shape[1]), "n_cal_windows": len(cal_ids)})
    cal_selected_thresholds["T41_B3_recalibrated"] = nested_cal_threshold(X_cal_b3, y_cal, g_cal, cap=0.05)

    p3_b3_raw_cal = p6_to_p3(np.array([[cal_probs["single_agent"][c]["probs"][k] for k in CLASS_CODES] for c in cal_ids]))
    cal_selected_thresholds["T41_B3_raw"] = select_far_threshold_exact(p3_b3_raw_cal, y_cal, cap=0.05)

    # 5. Fit E3 leave-one-role-out arbiters on Cal_R
    for dropped in ROLES:
        kept = tuple(r for r in ROLES if r != dropped)
        X_sub = stack_prob_logprob(cal_probs, cal_ids, kept)
        m_sub = make_logistic_recalibrator().fit(X_sub, y_cal)
        name = f"E3_drop_{dropped}_arbiter"
        save_fitted(name, m_sub, {"roles_kept": list(kept), "n_features": int(X_sub.shape[1]), "n_cal_windows": len(cal_ids)})
        cal_selected_thresholds[f"E3_drop_{dropped}"] = nested_cal_threshold(X_sub, y_cal, g_cal, cap=0.05)

    # 6. Fit exact archive-order RF comparators (142 Train_R and 177 full relay_train)
    rf_params = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
    y_train_142_str = np.array([truth[c]["diagnosis"] for c in train_ids], dtype=object)
    y_train_177_str = np.array([truth[c]["diagnosis"] for c in all_train_ids_archive], dtype=object)
    g_train_177 = np.array([relays[c] for c in all_train_ids_archive])
    y_train_177_int = np.array([CLS_TO_INT[x] for x in y_train_177_str], dtype=np.int64)

    X_base_map = {c.case_id: extract_features(c) for c in cases_archive}
    X_rich_map = {c.case_id: extract_rich_18path_features(c) for c in cases_archive}

    X_base_142 = np.vstack([X_base_map[c] for c in train_ids])
    X_base_cal = np.vstack([X_base_map[c] for c in cal_ids])
    X_base_177 = np.vstack([X_base_map[c] for c in all_train_ids_archive])

    X_rich_142 = np.vstack([X_rich_map[c] for c in train_ids])
    X_rich_cal = np.vstack([X_rich_map[c] for c in cal_ids])
    X_rich_177 = np.vstack([X_rich_map[c] for c in all_train_ids_archive])

    def rf_p3(model, X):
        order = [list(model.classes_).index(c) for c in CLASSES3]
        return model.predict_proba(X)[:, order]

    rf_b2_142 = make_model(rf_params).fit(X_base_142, y_train_142_str)
    save_fitted("B2_RF_142", rf_b2_142, {"n_features": int(X_base_142.shape[1]), "n_train_windows": len(train_ids), "archive_order": True, "rf_params": rf_params})
    cal_selected_thresholds["B2_RF_142"] = select_far_threshold_exact(rf_p3(rf_b2_142, X_base_cal), y_cal, cap=0.05)

    rf_rich_142 = make_model(rf_params).fit(X_rich_142, y_train_142_str)
    save_fitted("B2_RF_summary_matched_142", rf_rich_142, {"n_features": int(X_rich_142.shape[1]), "n_train_windows": len(train_ids), "archive_order": True, "rf_params": rf_params})
    cal_selected_thresholds["B2_RF_summary_matched_142"] = select_far_threshold_exact(rf_p3(rf_rich_142, X_rich_cal), y_cal, cap=0.05)

    rf_b2_177 = make_model(rf_params).fit(X_base_177, y_train_177_str)
    save_fitted("B2_RF_177", rf_b2_177, {"n_features": int(X_base_177.shape[1]), "n_train_windows": len(all_train_ids_archive), "archive_order": True, "rf_params": rf_params})
    oof_b2_177 = np.zeros((len(all_train_ids_archive), 3), dtype=np.float64)
    for tr, te in GroupKFold(5).split(X_base_177, y_train_177_int, g_train_177):
        oof_b2_177[te] = rf_p3(make_model(rf_params).fit(X_base_177[tr], y_train_177_str[tr]), X_base_177[te])
    cal_selected_thresholds["B2_RF_177"] = select_far_threshold_exact(oof_b2_177, y_train_177_int, cap=0.05)

    rf_rich_177 = make_model(rf_params).fit(X_rich_177, y_train_177_str)
    save_fitted("B2_RF_summary_matched_177", rf_rich_177, {"n_features": int(X_rich_177.shape[1]), "n_train_windows": len(all_train_ids_archive), "archive_order": True, "rf_params": rf_params})
    oof_rich_177 = np.zeros((len(all_train_ids_archive), 3), dtype=np.float64)
    for tr, te in GroupKFold(5).split(X_rich_177, y_train_177_int, g_train_177):
        oof_rich_177[te] = rf_p3(make_model(rf_params).fit(X_rich_177[tr], y_train_177_str[tr]), X_rich_177[te])
    cal_selected_thresholds["B2_RF_summary_matched_177"] = select_far_threshold_exact(oof_rich_177, y_train_177_int, cap=0.05)

    # 7. Hardened B2_RF_strong: 220 full-parity features, tuned strictly on 142 Train_R -> 35 Cal_R
    #    (self-only Cal_R macro-F1 under FAR <= 0.05), then 20-seed probability averaged (seeds 600..619).
    y_train_142_int = np.array([CLS_TO_INT[x] for x in y_train_142_str], dtype=np.int64)
    X_full220_map = {c.case_id: extract_full_parity_220_features(c) for c in cases_archive}
    X_full220_142 = np.vstack([X_full220_map[c] for c in train_ids])
    X_full220_cal = np.vstack([X_full220_map[c] for c in cal_ids])
    X_full220_177 = np.vstack([X_full220_map[c] for c in all_train_ids_archive])

    strong_winner, strong_grid_log = tune_strong_rf_on_cal(
        X_full220_142,
        y_train_142_str,
        y_train_142_int,
        X_full220_cal,
        y_cal,
        select_far_threshold_exact,
        rf_params,
        grid=STRONG_RF_GRID,
        screen_seeds=SCREEN_SEEDS,
        n_jobs=-1,
    )
    win_params = dict(rf_params)
    win_params.update(strong_winner["params"])

    rf_strong_142 = SeedAveragedRF(win_params, FINAL_ENSEMBLE_SEEDS, n_jobs=-1).fit(X_full220_142, y_train_142_str)
    save_fitted("B2_RF_strong_142", rf_strong_142, {
        "n_features": int(X_full220_142.shape[1]),
        "n_train_windows": len(train_ids),
        "archive_order": True,
        "selected_candidate": strong_winner["name"],
        "rf_params": strong_winner["params"],
        "n_ensemble_seeds": len(FINAL_ENSEMBLE_SEEDS),
        "ensemble_seeds": [int(FINAL_ENSEMBLE_SEEDS[0]), int(FINAL_ENSEMBLE_SEEDS[-1])],
    })
    cal_selected_thresholds["B2_RF_strong_142"] = select_far_threshold_exact(
        rf_strong_142.predict_proba(X_full220_cal), y_cal, cap=0.05
    )

    rf_strong_177 = SeedAveragedRF(win_params, FINAL_ENSEMBLE_SEEDS, n_jobs=-1).fit(X_full220_177, y_train_177_str)
    save_fitted("B2_RF_strong_177", rf_strong_177, {
        "n_features": int(X_full220_177.shape[1]),
        "n_train_windows": len(all_train_ids_archive),
        "archive_order": True,
        "selected_candidate": strong_winner["name"],
        "rf_params": strong_winner["params"],
        "n_ensemble_seeds": len(FINAL_ENSEMBLE_SEEDS),
        "ensemble_seeds": [int(FINAL_ENSEMBLE_SEEDS[0]), int(FINAL_ENSEMBLE_SEEDS[-1])],
    })
    oof_strong_177 = np.zeros((len(all_train_ids_archive), 3), dtype=np.float64)
    for tr, te in GroupKFold(5).split(X_full220_177, y_train_177_int, g_train_177):
        oof_strong_177[te] = SeedAveragedRF(win_params, SCREEN_SEEDS, n_jobs=-1).fit(
            X_full220_177[tr], y_train_177_str[tr]
        ).predict_proba(X_full220_177[te])
    cal_selected_thresholds["B2_RF_strong_177"] = select_far_threshold_exact(oof_strong_177, y_train_177_int, cap=0.05)

    frozen = {
        "schema": "t41_frozen_candidate_manifest_v1",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": git_head_sha(),
        "source_partition_used_for_all_fits": TRAIN_SPLIT,
        "split_manifest_id": manifest["manifest_id"],
        "split_manifest_sha256": sha256_file(args.manifest),
        "model_id": model_id,
        "seed": seed,
        "adapters": adapter_records,
        "fitted_models": fitted_records,
        "strong_rf_cal_tuning": {
            "feature_count": 220,
            "screen_seeds": list(SCREEN_SEEDS),
            "final_ensemble_seeds": [int(FINAL_ENSEMBLE_SEEDS[0]), int(FINAL_ENSEMBLE_SEEDS[-1])],
            "selected_candidate": strong_winner,
            "all_candidates_cal_r": strong_grid_log,
        },
        "cal_r_reference_thresholds_for_shift_transparency": cal_selected_thresholds,
        "training_cost": train_cost,
    }
    tmp = out_manifest.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(frozen, indent=1) + "\n", encoding="utf-8")
    tmp.replace(out_manifest)

    print("=== T41 FROZEN CANDIDATE MANIFEST WRITTEN (relay_train ONLY) ===")
    print("Manifest:", out_manifest)
    print("Adapters SHA-256:")
    for t, rec in adapter_records.items():
        print(f"  {t:14s}: {rec['adapter_sha256']} | Cal_R gen 1e-6={rec['cal_generation_fidelity_1e6']['all_citations_verified_1e6']}")
    print("Fitted Models SHA-256:")
    for name, rec in fitted_records.items():
        print(f"  {name:28s}: {rec['sha256']}")
    print("Cal_R reference t_mal (shift transparency):", json.dumps(cal_selected_thresholds, indent=2))


if __name__ == "__main__":
    main()
