"""T41 Stage 3: Separate hash-verified evaluation on relay_validation (Pass 2) or frozen test splits.

STRICT PROTOCOL & FIREWALL:
- Phase `infer` (GPU, label-free): verifies EVERY adapter SHA-256 against frozen_candidate_manifest.json,
  runs forward exact 6-way logprob inference + 60-window label-free greedy generation (max_new_tokens=300,
  tol=1e-6) on --split without ever importing or reading ground-truth labels or metadata.
- Phase `score` (CPU): verifies EVERY adapter & fitted-model SHA-256 against frozen_candidate_manifest.json,
  verifies relay disjointness from relay_train, and scores every declared system with:
    * Identical scalar t_mal selection grid [0.25, 0.85] step 0.01 under FAR <= 0.05 (ONLY permitted when
      --split == relay_validation and --threshold-mode == select_on_split; test splits MUST use
      --threshold-mode fixed_from_json!).
    * Headline figure on Validation Pass 2: validation-selected t_mal (labelled optimistic per Amendment 1),
      reported alongside Cal_R-selected t_mal (shift transparency) and argmax.
    * All AGENTS.md & experiment_plan_relay.json metrics: macro-F1, benign FAR, attack recall,
      uncertain-window accusations, insufficient-evidence outputs/coverage, execution failures,
      wrongful ledger reputation loss, Wilson 95% CIs, relay-clustered 2,000-resample bootstrap 95% CIs,
      exact Holm-McNemar tests, matched-recall FA curves + relay-clustered FA-diff bootstrap,
      E3 role-removal ablations, E4 exact 1e-6 provenance fidelity, and full cost per window.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import time
import zipfile

import joblib
import numpy as np
from scipy.stats import binomtest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.baseline import tune_threshold  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, SPLITS, TRAIN_SPLIT, VALIDATION_SPLIT, iter_cases, member  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.threshold import predict_threshold  # noqa: E402
from scripts.rich_rf_control import extract_rich_18path_features  # noqa: E402
from scripts.strong_rf_control import extract_full_parity_220_features  # noqa: E402
from scripts.t41_views import (  # noqa: E402
    CLASS_CODES,
    build_single_agent_messages,
    build_specialist_messages,
    verify_multi_view_citations,
    verify_provenance_citations,
)

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
CLS_TO_INT = {c: i for i, c in enumerate(CLASSES3)}
LEDGER_PENALTY = 0.1
T_REC_GRID = np.round(np.arange(0.05, 0.991, 0.005), 4)
TEST_SPLITS = ("relay_test", "easy_test", "hard_stress_test", "case_heldout_test")


def verify_test_freeze_guard(split, freeze_record_path, frozen_manifest_path):
    """Hard protocol guard: refuse to open ANY test split without a valid committed T13 freeze record."""
    if split not in TEST_SPLITS:
        return
    if freeze_record_path is None or not Path(freeze_record_path).exists():
        raise ValueError(
            f"PROTOCOL VIOLATION: test split {split!r} cannot be loaded without a valid --freeze-record JSON (T13 freeze)!"
        )
    rec = json.loads(Path(freeze_record_path).read_text(encoding="utf-8"))
    if rec.get("status") != "frozen":
        raise ValueError(
            f"PROTOCOL VIOLATION: freeze record {freeze_record_path} has status={rec.get('status')!r}, expected 'frozen'!"
        )
    allowed = rec.get("allowed_splits", [])
    if split not in allowed:
        raise ValueError(
            f"PROTOCOL VIOLATION: split {split!r} is not listed in freeze record allowed_splits={allowed!r}!"
        )
    expected_sha = rec.get("frozen_candidate_manifest_sha256")
    actual_sha = sha256_file(frozen_manifest_path)
    if not isinstance(expected_sha, str) or not expected_sha or expected_sha != actual_sha:
        raise ValueError(
            f"PROTOCOL VIOLATION: freeze record must provide matching frozen_candidate_manifest_sha256 "
            f"(got {expected_sha!r}, expected {actual_sha!r})!"
        )


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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


def verify_adapter_hash(run_dir, frozen_manifest, task):
    rec = frozen_manifest["adapters"][task]
    adir = Path(run_dir) / rec["relative_dir"]
    _, actual_sha = hash_directory(adir)
    if actual_sha != rec["adapter_sha256"]:
        raise AssertionError(
            f"HASH MISMATCH for adapter {task}: expected {rec['adapter_sha256']}, got {actual_sha}"
        )
    return adir


def verify_all_frozen_hashes(run_dir, frozen_manifest):
    for task in (*ROLES, "single_agent"):
        verify_adapter_hash(run_dir, frozen_manifest, task)
    for name, rec in frozen_manifest["fitted_models"].items():
        path = Path(run_dir) / rec["relative_path"]
        actual_sha = sha256_file(path)
        if actual_sha != rec["sha256"]:
            raise AssertionError(
                f"HASH MISMATCH for fitted model {name}: expected {rec['sha256']}, got {actual_sha}"
            )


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


def wilson_ci95(k, n, z=1.959963984540054):
    if n <= 0:
        return [None, None]
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return [round(max(0.0, center - half), 5), round(min(1.0, center + half), 5)]


def relay_bootstrap_single(y_int, pred_int, groups, n_boot=2000, seed=630):
    unique = np.unique(groups)
    idx_map = [np.flatnonzero(groups == g) for g in unique]
    n_rel = len(unique)
    cm_r = np.zeros((n_rel, 3, 3), dtype=np.int64)
    for i, idx in enumerate(idx_map):
        cm_r[i] = np.bincount(y_int[idx] * 3 + pred_int[idx], minlength=9).reshape(3, 3)

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_rel, size=(n_boot, n_rel))
    f1s = np.empty(n_boot, dtype=np.float64)
    fars = np.empty(n_boot, dtype=np.float64)
    recs = np.empty(n_boot, dtype=np.float64)
    covs = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        w = np.bincount(draws[b], minlength=n_rel)
        cm = np.tensordot(w, cm_r, axes=1)
        tp = np.diag(cm).astype(np.float64)
        denom = 2.0 * tp + (cm.sum(0) - tp) + (cm.sum(1) - tp)
        f1s[b] = np.where(denom > 0, 2.0 * tp / np.maximum(denom, 1.0), 0.0).mean()
        ben_tot = cm[0].sum()
        mal_tot = cm[2].sum()
        tot = cm.sum()
        fars[b] = cm[0, 2] / ben_tot if ben_tot > 0 else np.nan
        recs[b] = cm[2, 2] / mal_tot if mal_tot > 0 else np.nan
        covs[b] = (cm[:, 0].sum() + cm[:, 2].sum()) / tot if tot > 0 else np.nan

    def pct(arr, digits):
        v = arr[~np.isnan(arr)]
        return [round(float(np.percentile(v, 2.5)), digits), round(float(np.percentile(v, 97.5)), digits)]

    return {
        "n_relays": int(n_rel),
        "n_boot": n_boot,
        "macro_f1_ci95": pct(f1s, 4),
        "far_ci95": pct(fars, 5),
        "mal_rec_ci95": pct(recs, 5),
        "coverage_ci95": pct(covs, 5),
    }


def paired_bootstrap_f1_and_acc(y_int, pred_a, pred_b, groups, n_boot=2000, seed=630):
    unique = np.unique(groups)
    idx_map = [np.flatnonzero(groups == g) for g in unique]
    n_rel = len(unique)
    cm_a = np.zeros((n_rel, 3, 3), dtype=np.int64)
    cm_b = np.zeros((n_rel, 3, 3), dtype=np.int64)
    for i, idx in enumerate(idx_map):
        cm_a[i] = np.bincount(y_int[idx] * 3 + pred_a[idx], minlength=9).reshape(3, 3)
        cm_b[i] = np.bincount(y_int[idx] * 3 + pred_b[idx], minlength=9).reshape(3, 3)

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_rel, size=(n_boot, n_rel))
    f1_diffs = np.empty(n_boot, dtype=np.float64)
    acc_diffs = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        w = np.bincount(draws[b], minlength=n_rel)
        ca = np.tensordot(w, cm_a, axes=1)
        cb = np.tensordot(w, cm_b, axes=1)
        tpa = np.diag(ca).astype(np.float64)
        da = 2.0 * tpa + (ca.sum(0) - tpa) + (ca.sum(1) - tpa)
        fa = np.where(da > 0, 2.0 * tpa / np.maximum(da, 1.0), 0.0).mean()
        tpb = np.diag(cb).astype(np.float64)
        db = 2.0 * tpb + (cb.sum(0) - tpb) + (cb.sum(1) - tpb)
        fb = np.where(db > 0, 2.0 * tpb / np.maximum(db, 1.0), 0.0).mean()
        f1_diffs[b] = fa - fb
        acc_diffs[b] = (tpa.sum() - tpb.sum()) / max(ca.sum(), 1)

    pt_a, _ = fast_macro_f1(y_int, pred_a)
    pt_b, _ = fast_macro_f1(y_int, pred_b)
    acc_a = float((pred_a == y_int).mean())
    acc_b = float((pred_b == y_int).mean())
    return {
        "f1_diff": round(pt_a - pt_b, 4),
        "f1_ci95": [round(float(np.percentile(f1_diffs, 2.5)), 4), round(float(np.percentile(f1_diffs, 97.5)), 4)],
        "p_boot_f1_gt_0": round(float((f1_diffs > 0).mean()), 4),
        "acc_diff": round(acc_a - acc_b, 4),
        "acc_ci95": [round(float(np.percentile(acc_diffs, 2.5)), 4), round(float(np.percentile(acc_diffs, 97.5)), 4)],
    }


def exact_mcnemar(y_int, pred_a, pred_b):
    ok_a = (pred_a == y_int)
    ok_b = (pred_b == y_int)
    a_only = int((ok_a & (~ok_b)).sum())
    b_only = int(((~ok_a) & ok_b).sum())
    n_disc = a_only + b_only
    p_val = float(binomtest(min(a_only, b_only), n_disc, 0.5, alternative="two-sided").pvalue) if n_disc > 0 else 1.0
    return {"a_only_correct": a_only, "b_only_correct": b_only, "discordant": n_disc, "p_raw": round(p_val, 6)}


def apply_holm(tests_dict, family_keys):
    """Add Holm-adjusted p-values in place for the declared primary family."""
    items = sorted(((tests_dict[k]["mcnemar"]["p_raw"], k) for k in family_keys), key=lambda x: x[0])
    m = len(items)
    running_max = 0.0
    for i, (p_raw, k) in enumerate(items):
        adj = min(1.0, p_raw * (m - i))
        running_max = max(running_max, adj)
        tests_dict[k]["mcnemar"]["p_holm"] = round(running_max, 6)
        tests_dict[k]["mcnemar"]["holm_family_size"] = m


def fa_at_matched_recall(p3, y_int, recall_targets=(0.88, 0.90, 0.91, 0.92)):
    ben = (y_int == 0)
    mal = (y_int == 2)
    ben_n = max(int(ben.sum()), 1)
    mal_n = max(int(mal.sum()), 1)
    pts = []
    for t in T_REC_GRID:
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
        best = min(feas, key=lambda x: (x[2], -x[5], -x[1], -x[0]))
        entry = {
            "t_mal": best[0],
            "achieved_recall": f"{best[4]}/{mal_n} ({100*best[1]:.2f}%)",
            "benign_fa": f"{best[3]}/{ben_n} ({100*best[2]:.2f}%)",
            "far_value": round(best[2], 5),
            "macro_f1": round(best[5], 4),
        }
        if best[0] <= 0.05 + 1e-9:
            entry["operating_point_note"] = "argmax_ceiling_only"
        out[f"rec>={int(round(100*target))}%"] = entry
    return out


def bootstrap_fa_diff_at_matched_recall(p3_a, p3_b, y_int, groups, recall_targets=(0.88, 0.90, 0.91, 0.92), n_boot=2000, seed=630):
    unique = np.unique(groups)
    idx_map = [np.flatnonzero(groups == g) for g in unique]
    n_rel = len(unique)
    n_t = len(T_REC_GRID)
    ben_rel = np.array([int((y_int[idx] == 0).sum()) for idx in idx_map], dtype=np.int64)
    mal_rel = np.array([int((y_int[idx] == 2).sum()) for idx in idx_map], dtype=np.int64)

    def precompute_rel_grid(p3):
        fa_rt = np.zeros((n_rel, n_t), dtype=np.int64)
        md_rt = np.zeros((n_rel, n_t), dtype=np.int64)
        for ti, t in enumerate(T_REC_GRID):
            is_mal = (apply_far_threshold_int(p3, t) == 2)
            for ri, idx in enumerate(idx_map):
                yi = y_int[idx]
                mi = is_mal[idx]
                fa_rt[ri, ti] = int((mi & (yi == 0)).sum())
                md_rt[ri, ti] = int((mi & (yi == 2)).sum())
        return fa_rt, md_rt

    fa_a, md_a = precompute_rel_grid(p3_a)
    fa_b, md_b = precompute_rel_grid(p3_b)
    tot_ben, tot_mal = int(ben_rel.sum()), int(mal_rel.sum())
    fa_a_tot, md_a_tot = fa_a.sum(axis=0), md_a.sum(axis=0)
    fa_b_tot, md_b_tot = fa_b.sum(axis=0), md_b.sum(axis=0)

    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_rel, size=(n_boot, n_rel))
    weights = np.zeros((n_boot, n_rel), dtype=np.float64)
    for b in range(n_boot):
        weights[b] = np.bincount(draws[b], minlength=n_rel)

    ben_b = weights @ ben_rel
    mal_b = weights @ mal_rel
    rec_a_b = (weights @ md_a) / np.maximum(mal_b[:, None], 1.0)
    far_a_b = (weights @ fa_a) / np.maximum(ben_b[:, None], 1.0)
    rec_b_b = (weights @ md_b) / np.maximum(mal_b[:, None], 1.0)
    far_b_b = (weights @ fa_b) / np.maximum(ben_b[:, None], 1.0)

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
        diffs = far_a_min - far_b_min
        n_feas = int(both_feas.sum())
        entry = {
            "far_diff_a_minus_b": round(pt_a - pt_b, 5),
            "ci95": [round(float(np.percentile(diffs, 2.5)), 5), round(float(np.percentile(diffs, 97.5)), 5)],
            "p_boot_a_lower_fa": round(float((diffs < 0).mean()), 4),
            "feasible_resamples": f"{n_feas}/{n_boot}",
        }
        if n_feas < n_boot:
            entry["ci_note"] = "conditional_on_feasible_resamples"
        out[key] = entry
    return out


def full_metrics_dict(y_int, pred_int, detailed, groups, n_failures=0):
    f1, per = fast_macro_f1(y_int, pred_int)
    ben, unc, mal = (y_int == 0), (y_int == 1), (y_int == 2)
    n = int(len(y_int))
    fa, fa_d = int(((pred_int == 2) & ben).sum()), int(ben.sum())
    md, md_d = int(((pred_int == 2) & mal).sum()), int(mal.sum())
    ua, ua_d = int(((pred_int == 2) & unc).sum()), int(unc.sum())
    ins = int((pred_int == 1).sum())
    decided = n - ins - n_failures
    correct = int((pred_int == y_int).sum())
    pred_str = np.array([CLASSES3[i] for i in pred_int], dtype=object)
    boot = relay_bootstrap_single(y_int, pred_int, groups, n_boot=2000, seed=630)
    return {
        "windows": n,
        "execution_failures": f"{n_failures}/{n}",
        "macro_f1": round(f1, 4),
        "macro_f1_relay_boot_ci95": boot["macro_f1_ci95"],
        "per_class_f1_b_i_m": [round(float(x), 4) for x in per],
        "accuracy": f"{correct}/{n} ({100*correct/max(n,1):.2f}%)",
        "benign_fa": f"{fa}/{fa_d} ({100*fa/max(fa_d,1):.2f}%)",
        "far_value": round(fa / max(fa_d, 1), 5),
        "far_wilson_ci95": wilson_ci95(fa, fa_d),
        "far_relay_boot_ci95": boot["far_ci95"],
        "malicious_detected": f"{md}/{md_d} ({100*md/max(md_d,1):.2f}%)",
        "mal_rec_value": round(md / max(md_d, 1), 5),
        "mal_rec_wilson_ci95": wilson_ci95(md, md_d),
        "mal_rec_relay_boot_ci95": boot["mal_rec_ci95"],
        "uncertain_accused": f"{ua}/{ua_d} ({100*ua/max(ua_d,1):.2f}%)",
        "insufficient_outputs": f"{ins}/{n} ({100*ins/max(n,1):.2f}%)",
        "coverage": f"{decided}/{n} ({100*decided/max(n,1):.2f}%)",
        "coverage_relay_boot_ci95": boot["coverage_ci95"],
        "wrongful_ledger_loss_benign": round(fa * LEDGER_PENALTY, 2),
        "wrongful_ledger_loss_benign_plus_unc": round((fa + ua) * LEDGER_PENALTY, 2),
        "by_detailed_label": {lbl: dict(Counter(pred_str[detailed == lbl].tolist())) for lbl in sorted(set(detailed.tolist()))},
    }


def load_scoring_metadata_for_split(archive, split):
    """Evaluation-side ONLY: read true_behavior, 3-class diagnosis, and monitored_node relay ID."""
    from iov_diagnosis.scoring import load_truth

    truth = {t["case_id"]: t for t in load_truth(archive, split)}
    relays = {}
    with zipfile.ZipFile(archive) as handle, handle.open(member(split)) as source:
        for line in source:
            row = json.loads(line)
            payload = json.loads(next(m for m in row["messages"] if m["role"] == "user")["content"])
            relays[row["sample_id"]] = payload["monitored_node"]
    return truth, relays


# ==============================================================================
# PHASE 1: GPU INFERENCE (STRICTLY LABEL-FREE)
# ==============================================================================
def run_infer_phase(args):
    verify_test_freeze_guard(args.split, args.freeze_record, args.frozen_manifest)

    import torch
    import torch.nn.functional as F
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    frozen = json.loads(args.frozen_manifest.read_text(encoding="utf-8"))
    adapter_dir = verify_adapter_hash(args.run_dir, frozen, args.task)

    out_dir = args.output_dir / "infer" / args.task
    out_dir.mkdir(parents=True, exist_ok=True)
    probs_path = out_dir / "probs.jsonl"
    gen_path = out_dir / "gen_check.jsonl"
    meta_path = out_dir / "infer_meta.json"

    cases = [c for c in iter_cases(args.archive, args.split) if c.status != "invalid_input"]
    if probs_path.exists() and meta_path.exists() and len(probs_path.read_text(encoding="utf-8").splitlines()) == len(cases):
        old_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if old_meta.get("adapter_sha256") == frozen["adapters"][args.task]["adapter_sha256"]:
            print(f"SKIP infer {args.split}/{args.task}: already complete with matching adapter hash", flush=True)
            return

    t0 = time.perf_counter()
    model_id = frozen["model_id"]
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    class_ids = []
    for code in CLASS_CODES:
        toks = tokenizer.encode(code, add_special_tokens=False)
        assert len(toks) == 1
        class_ids.append(toks[0])
    class_ids_t = torch.tensor(class_ids, dtype=torch.long, device="cuda")

    examples = []
    for c in cases:
        if args.task == "single_agent":
            view_obj, msgs = build_single_agent_messages(c)
        else:
            view_obj, msgs = build_specialist_messages(c, args.task)
        txt = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        p_ids = tokenizer.encode(txt, add_special_tokens=False)
        examples.append({"case_id": c.case_id, "p_ids": p_ids, "view": view_obj})

    base = AutoModelForCausalLM.from_pretrained(
        model_id, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    model = PeftModel.from_pretrained(base, adapter_dir)
    model.eval()

    # Exact forward 6-way logprob pass
    t_fwd0 = time.perf_counter()
    order = sorted(range(len(examples)), key=lambda i: len(examples[i]["p_ids"]))
    probs_out = np.zeros((len(examples), 6), dtype=np.float64)
    logits_out = np.zeros((len(examples), 6), dtype=np.float64)
    with torch.no_grad():
        for s in range(0, len(order), args.eval_batch):
            idxs = order[s:s + args.eval_batch]
            batch = [examples[i] for i in idxs]
            max_p = max(len(x["p_ids"]) for x in batch)
            B = len(batch)
            inp = torch.full((B, max_p), pad_id, dtype=torch.long)
            am = torch.zeros((B, max_p), dtype=torch.long)
            for j, x in enumerate(batch):
                p = x["p_ids"]
                inp[j, max_p - len(p):] = torch.tensor(p, dtype=torch.long)
                am[j, max_p - len(p):] = 1
            inp, am = inp.cuda(non_blocking=True), am.cuda(non_blocking=True)
            out = model(input_ids=inp, attention_mask=am, use_cache=False, logits_to_keep=1)
            cls_logits = out.logits[:, -1, :].index_select(-1, class_ids_t).float()
            probs = F.softmax(cls_logits, dim=-1).cpu().numpy().astype(np.float64)
            probs = probs / np.clip(probs.sum(axis=1, keepdims=True), 1e-12, None)
            lgs = cls_logits.cpu().numpy().astype(np.float64)
            for j, orig_i in enumerate(idxs):
                probs_out[orig_i] = probs[j]
                logits_out[orig_i] = lgs[j]
    fwd_s = round(time.perf_counter() - t_fwd0, 2)

    tmp = probs_path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for ex, p, lg in zip(examples, probs_out, logits_out):
            fh.write(json.dumps({
                "case_id": ex["case_id"],
                "prompt_tokens": len(ex["p_ids"]),
                "probs": {CLASS_CODES[i]: round(float(p[i]), 6) for i in range(6)},
                "logits": {CLASS_CODES[i]: round(float(lg[i]), 5) for i in range(6)},
            }) + "\n")
    tmp.replace(probs_path)

    # Label-free deterministic sample of gen_sample_n windows for exact 1e-6 provenance generation audit
    t_gen0 = time.perf_counter()
    rng = random.Random(args.gen_seed)
    sorted_idx = sorted(range(len(examples)), key=lambda i: examples[i]["case_id"])
    rng.shuffle(sorted_idx)
    chosen = sorted(sorted_idx[: min(args.gen_sample_n, len(examples))])

    token0_match = 0
    json_ok = 0
    cite_all_valid = 0
    total_cites = 0
    passed_cites = 0
    truncated = 0
    gen_records = []
    with torch.no_grad():
        for i in chosen:
            ex = examples[i]
            fwd_top = CLASS_CODES[int(probs_out[i].argmax())]
            inp = torch.tensor([ex["p_ids"]], dtype=torch.long, device="cuda")
            am = torch.ones_like(inp)
            gen = model.generate(
                input_ids=inp,
                attention_mask=am,
                max_new_tokens=args.max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
            gen_toks = gen[0, inp.shape[1]:]
            hit_limit = int(gen_toks.shape[0]) >= args.max_new_tokens and int(gen_toks[-1].item()) != tokenizer.eos_token_id
            if hit_limit:
                truncated += 1
            text = tokenizer.decode(gen_toks, skip_special_tokens=True).strip()
            lines = text.splitlines()
            first = lines[0].strip() if lines else ""
            t0_ok = (first == fwd_top)
            if t0_ok:
                token0_match += 1
            j_ok = False
            c_ok = False
            vres = {"passed": 0, "total": 0, "all_valid": False}
            if len(lines) >= 2:
                try:
                    obj = json.loads("\n".join(lines[1:]))
                    j_ok = True
                    json_ok += 1
                    cites = obj.get("citations", [])
                    if args.task == "single_agent":
                        vres = verify_multi_view_citations(ex["view"], cites, tol=1e-6)
                    else:
                        vres = verify_provenance_citations(ex["view"], cites, tol=1e-6)
                    total_cites += vres["total"]
                    passed_cites += vres["passed"]
                    c_ok = bool(vres["all_valid"])
                    if c_ok:
                        cite_all_valid += 1
                except Exception:
                    pass
            gen_records.append({
                "case_id": ex["case_id"],
                "forward_top1": fwd_top,
                "greedy_top1": first,
                "token0_match": t0_ok,
                "completion_tokens": int(gen_toks.shape[0]),
                "truncated": hit_limit,
                "valid_json": j_ok,
                "citations_passed_1e6": vres["passed"],
                "citations_total": vres["total"],
                "all_citations_verified_1e6": c_ok,
                "raw_text": text,
            })
    gen_s = round(time.perf_counter() - t_gen0, 2)

    tmp_g = gen_path.with_suffix(".jsonl.tmp")
    with tmp_g.open("w", encoding="utf-8") as fh:
        for r in gen_records:
            fh.write(json.dumps(r) + "\n")
    tmp_g.replace(gen_path)

    n_gen = len(chosen)
    toks = [len(x["p_ids"]) for x in examples]
    meta = {
        "split": args.split,
        "task": args.task,
        "model_id": model_id,
        "adapter_sha256": frozen["adapters"][args.task]["adapter_sha256"],
        "probs_sha256": sha256_file(probs_path),
        "n_windows": len(examples),
        "med_prompt_tokens": int(np.median(toks)),
        "mean_prompt_tokens": round(float(np.mean(toks)), 1),
        "max_prompt_tokens": int(max(toks)),
        "forward_eval_seconds": fwd_s,
        "forward_seconds_per_window": round(fwd_s / max(len(examples), 1), 5),
        "gen_check_seconds": gen_s,
        "total_infer_seconds": round(time.perf_counter() - t0, 2),
        "generation_fidelity_1e6": {
            "sampled": n_gen,
            "sampling_mode": "label_free_deterministic_case_id_shuffle",
            "max_new_tokens": args.max_new_tokens,
            "tolerance": 1e-6,
            "truncated": truncated,
            "token0_greedy_matches_forward_argmax": f"{token0_match}/{n_gen}",
            "valid_json": f"{json_ok}/{n_gen}",
            "all_citations_verified_1e6": f"{cite_all_valid}/{n_gen}",
            "all_citations_verified_count": cite_all_valid,
            "per_citation_verified_1e6_parsed_context": f"{passed_cites}/{total_cites}",
        },
    }
    tmp_m = meta_path.with_suffix(".json.tmp")
    tmp_m.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    tmp_m.replace(meta_path)
    print("INFER_DONE:", json.dumps({
        "split": args.split, "task": args.task, "n": len(examples),
        "fwd_s": fwd_s, "med_tok": meta["med_prompt_tokens"],
        "gen_1e6": meta["generation_fidelity_1e6"]["all_citations_verified_1e6"],
        "trunc": truncated,
    }), flush=True)


# ==============================================================================
# PHASE 2: CPU SCORING (EVALUATION-SIDE ONLY)
# ==============================================================================
def run_score_phase(args):
    verify_test_freeze_guard(args.split, args.freeze_record, args.frozen_manifest)
    if args.threshold_mode == "select_on_split" and args.split != VALIDATION_SPLIT:
        raise ValueError(
            f"PROTOCOL VIOLATION: threshold_mode='select_on_split' is ONLY permitted on {VALIDATION_SPLIT!r}, not {args.split!r}!"
        )
    if args.threshold_mode == "fixed_from_json" and args.thresholds_json is None:
        raise ValueError("--thresholds-json is required when --threshold-mode=fixed_from_json")

    frozen = json.loads(args.frozen_manifest.read_text(encoding="utf-8"))
    verify_all_frozen_hashes(args.run_dir, frozen)

    # Load scoring truth & relay grouping IDs strictly on evaluation side
    truth, relays = load_scoring_metadata_for_split(args.archive, args.split)
    _, train_relays = load_scoring_metadata_for_split(args.archive, TRAIN_SPLIT)
    split_relay_set = set(relays.values())
    train_relay_set = set(train_relays.values())
    # Relay-disjointness holds strictly for relay_validation and relay_test (grouped by relay from relay-split-v1);
    # the three course-supplied challenge partitions (easy_test, hard_stress_test, case_heldout_test) are independent.
    overlap_count = len(split_relay_set & train_relay_set)
    if args.split in (VALIDATION_SPLIT, "relay_test"):
        assert overlap_count == 0, f"Unexpected relay overlap with relay_train in {args.split}: {overlap_count}"

    cases_all = list(iter_cases(args.archive, args.split))
    valid_cases = [c for c in cases_all if c.status != "invalid_input"]
    n_invalid = len(cases_all) - len(valid_cases)
    assert n_invalid == 0, f"Unexpected invalid_input cases in {args.split}: {n_invalid}"
    case_ids = [c.case_id for c in valid_cases]

    y_int = np.array([CLS_TO_INT[truth[c]["diagnosis"]] for c in case_ids], dtype=np.int64)
    detailed = np.array([truth[c]["detailed_label"] for c in case_ids])
    groups = np.array([relays[c] for c in case_ids])

    # Load verified LLM inference outputs
    infer_probs = {}
    infer_meta = {}
    for task in (*ROLES, "single_agent"):
        tdir = args.output_dir / "infer" / task
        meta = json.loads((tdir / "infer_meta.json").read_text(encoding="utf-8"))
        assert meta["split"] == args.split
        assert meta["adapter_sha256"] == frozen["adapters"][task]["adapter_sha256"]
        assert sha256_file(tdir / "probs.jsonl") == meta["probs_sha256"]
        pmap = load_jsonl_map(tdir / "probs.jsonl")
        assert set(pmap.keys()) == set(case_ids)
        infer_probs[task] = pmap
        infer_meta[task] = meta

    # Load verified frozen fitted models
    def load_model(name):
        return joblib.load(args.run_dir / frozen["fitted_models"][name]["relative_path"])

    def rf_p3(model, X):
        order = [list(model.classes_).index(c) for c in CLASSES3]
        return model.predict_proba(X)[:, order]

    X_base = np.vstack([extract_features(c) for c in valid_cases])
    X_rich = np.vstack([extract_rich_18path_features(c) for c in valid_cases])
    X_full220 = np.vstack([extract_full_parity_220_features(c) for c in valid_cases])

    p3_by_sys = {
        "T41_MA_R1": load_model("T41_MA_R1_arbiter").predict_proba(stack_prob_logprob(infer_probs, case_ids, ROLES)),
        "T41_B3_recalibrated": load_model("T41_B3_recalibrator").predict_proba(stack_prob_logprob(infer_probs, case_ids, ("single_agent",))),
        "T41_B3_raw": p6_to_p3(np.array([[infer_probs["single_agent"][c]["probs"][k] for k in CLASS_CODES] for c in case_ids])),
        "B2_RF_142": rf_p3(load_model("B2_RF_142"), X_base),
        "B2_RF_summary_matched_142": rf_p3(load_model("B2_RF_summary_matched_142"), X_rich),
        "B2_RF_strong_142": load_model("B2_RF_strong_142").predict_proba(X_full220),
        "B2_RF_177": rf_p3(load_model("B2_RF_177"), X_base),
        "B2_RF_summary_matched_177": rf_p3(load_model("B2_RF_summary_matched_177"), X_rich),
        "B2_RF_strong_177": load_model("B2_RF_strong_177").predict_proba(X_full220),
    }
    for dropped in ROLES:
        kept = tuple(r for r in ROLES if r != dropped)
        p3_by_sys[f"E3_drop_{dropped}"] = load_model(f"E3_drop_{dropped}_arbiter").predict_proba(
            stack_prob_logprob(infer_probs, case_ids, kept)
        )

    # B1 threshold baseline (exact iov_diagnosis.baseline rule)
    if args.threshold_mode == "select_on_split":
        b1_cfg, _ = tune_threshold(args.archive, 0.05, validation_split=args.split)
        b1_cutoff = b1_cfg["threshold"]
    else:
        fixed_thr = json.loads(args.thresholds_json.read_text(encoding="utf-8"))
        b1_cutoff = float(fixed_thr["B1_threshold_cutoff"])
    b1_preds_str = [predict_threshold(c, b1_cutoff)["diagnosis"] for c in valid_cases]
    b1_pred_int = np.array([CLS_TO_INT[x] for x in b1_preds_str], dtype=np.int64)

    # Thresholds for all probabilistic systems
    cal_ref_thr = frozen["cal_r_reference_thresholds_for_shift_transparency"]
    fixed_thr_map = json.loads(args.thresholds_json.read_text(encoding="utf-8"))["systems"] if args.threshold_mode == "fixed_from_json" else None

    selected_thresholds_out = {"split": args.split, "B1_threshold_cutoff": b1_cutoff, "systems": {}}
    systems_report = {
        "B1_threshold": {
            "cutoff": b1_cutoff,
            "headline": full_metrics_dict(y_int, b1_pred_int, detailed, groups),
        }
    }
    headline_preds = {"B1_threshold": b1_pred_int}

    for name, p3 in p3_by_sys.items():
        if args.threshold_mode == "select_on_split":
            sel = select_far_threshold_exact(p3, y_int, cap=0.05)
            t_headline = sel["t_mal"]
            sel_meta = sel
        else:
            t_headline = float(fixed_thr_map[name]["t_mal"])
            sel_meta = {"t_mal": t_headline, "source": str(args.thresholds_json)}

        selected_thresholds_out["systems"][name] = sel_meta
        pred_headline = apply_far_threshold_int(p3, t_headline)
        headline_preds[name] = pred_headline

        t_cal = float(cal_ref_thr[name]["t_mal"])
        pred_cal = apply_far_threshold_int(p3, t_cal)
        pred_arg = p3.argmax(axis=1)

        systems_report[name] = {
            "headline_operating_point": (
                "validation_selected_t_mal_optimistic_dev_estimate"
                if args.threshold_mode == "select_on_split"
                else "frozen_validation_selected_t_mal"
            ),
            "headline_selection": sel_meta,
            "headline": full_metrics_dict(y_int, pred_headline, detailed, groups),
            "cal_r_t_mal_reference": t_cal,
            "cal_r_threshold_applied": full_metrics_dict(y_int, pred_cal, detailed, groups),
            "argmax": full_metrics_dict(y_int, pred_arg, detailed, groups),
            "fa_at_matched_recall": fa_at_matched_recall(p3, y_int),
        }

    # Standalone specialist argmax diagnostics
    standalone_roles = {}
    for r in ROLES:
        p3_r = p6_to_p3(np.array([[infer_probs[r][c]["probs"][k] for k in CLASS_CODES] for c in case_ids]))
        m_r = full_metrics_dict(y_int, p3_r.argmax(axis=1), detailed, groups)
        standalone_roles[r] = {k: v for k, v in m_r.items() if k != "by_detailed_label"}

    # Paired comparisons: T41_MA_R1 vs every comparator (and T41_B3_recalibrated vs RF comparators)
    primary_family = ["B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated"]
    all_comps = [
        "B1_threshold",
        "B2_RF_142",
        "B2_RF_summary_matched_142",
        "B2_RF_strong_142",
        "B2_RF_177",
        "B2_RF_summary_matched_177",
        "B2_RF_strong_177",
        "T41_B3_recalibrated",
        "T41_B3_raw",
    ]
    paired_vs_ma = {}
    for comp in all_comps:
        paired_vs_ma[f"T41_MA_R1_vs_{comp}"] = {
            "relay_bootstrap": paired_bootstrap_f1_and_acc(y_int, headline_preds["T41_MA_R1"], headline_preds[comp], groups),
            "mcnemar": exact_mcnemar(y_int, headline_preds["T41_MA_R1"], headline_preds[comp]),
        }
    apply_holm(paired_vs_ma, [f"T41_MA_R1_vs_{c}" for c in primary_family])

    paired_vs_b3 = {}
    for comp in ("B2_RF_142", "B2_RF_summary_matched_142", "B2_RF_strong_142", "B2_RF_177", "B2_RF_summary_matched_177", "B2_RF_strong_177", "T41_B3_raw"):
        paired_vs_b3[f"T41_B3_recalibrated_vs_{comp}"] = {
            "relay_bootstrap": paired_bootstrap_f1_and_acc(y_int, headline_preds["T41_B3_recalibrated"], headline_preds[comp], groups),
            "mcnemar": exact_mcnemar(y_int, headline_preds["T41_B3_recalibrated"], headline_preds[comp]),
        }

    # Relay-clustered matched-recall FA difference bootstraps
    fa_diff_boot = {
        "T41_MA_R1_minus_B2_RF_142": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["B2_RF_142"], y_int, groups),
        "T41_MA_R1_minus_B2_RF_summary_matched_142": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["B2_RF_summary_matched_142"], y_int, groups),
        "T41_MA_R1_minus_B2_RF_strong_142": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["B2_RF_strong_142"], y_int, groups),
        "T41_MA_R1_minus_B2_RF_177": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["B2_RF_177"], y_int, groups),
        "T41_MA_R1_minus_B2_RF_summary_matched_177": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["B2_RF_summary_matched_177"], y_int, groups),
        "T41_MA_R1_minus_B2_RF_strong_177": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["B2_RF_strong_177"], y_int, groups),
        "T41_MA_R1_minus_T41_B3_recalibrated": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_MA_R1"], p3_by_sys["T41_B3_recalibrated"], y_int, groups),
        "T41_B3_recalibrated_minus_B2_RF_142": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_B3_recalibrated"], p3_by_sys["B2_RF_142"], y_int, groups),
        "T41_B3_recalibrated_minus_B2_RF_strong_142": bootstrap_fa_diff_at_matched_recall(p3_by_sys["T41_B3_recalibrated"], p3_by_sys["B2_RF_strong_142"], y_int, groups),
    }

    # E4 provenance verification summary across all 5 models
    e4_provenance = {task: infer_meta[task]["generation_fidelity_1e6"] for task in (*ROLES, "single_agent")}

    # Cost accounting per window
    ma_med_toks = sum(infer_meta[r]["med_prompt_tokens"] for r in ROLES)
    ma_fwd_s = sum(infer_meta[r]["forward_eval_seconds"] for r in ROLES)
    b3_med_toks = infer_meta["single_agent"]["med_prompt_tokens"]
    b3_fwd_s = infer_meta["single_agent"]["forward_eval_seconds"]
    cost_accounting = {
        "per_task_infer": {
            t: {
                "med_prompt_tokens": infer_meta[t]["med_prompt_tokens"],
                "max_prompt_tokens": infer_meta[t]["max_prompt_tokens"],
                "forward_eval_seconds": infer_meta[t]["forward_eval_seconds"],
                "forward_seconds_per_window": infer_meta[t]["forward_seconds_per_window"],
                "gen_check_seconds": infer_meta[t]["gen_check_seconds"],
            }
            for t in (*ROLES, "single_agent")
        },
        "T41_MA_R1": {
            "calls_per_window": 4.0,
            "median_prompt_tokens_per_window": ma_med_toks,
            "forward_gpu_seconds_per_window": round(ma_fwd_s / len(case_ids), 5),
            "pure_train_gpu_hours": frozen["training_cost"]["T41_MA_R1_4_roles_pure_train_gpu_hours"],
            "total_train_plus_cal_gpu_hours": frozen["training_cost"]["T41_MA_R1_4_roles_total_train_plus_cal_gpu_hours"],
        },
        "T41_B3_recalibrated": {
            "calls_per_window": 1.0,
            "median_prompt_tokens_per_window": b3_med_toks,
            "forward_gpu_seconds_per_window": round(b3_fwd_s / len(case_ids), 5),
            "pure_train_gpu_hours": frozen["training_cost"]["T41_B3_single_agent_pure_train_gpu_hours"],
            "total_train_plus_cal_gpu_hours": frozen["training_cost"]["T41_B3_single_agent_total_train_plus_cal_gpu_hours"],
        },
    }

    report = {
        "schema": "t41_eval_report_v1",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "split": args.split,
        "threshold_mode": args.threshold_mode,
        "n_windows": len(case_ids),
        "n_relays": int(len(split_relay_set)),
        "frozen_candidate_manifest": str(args.frozen_manifest),
        "frozen_candidate_manifest_sha256": sha256_file(args.frozen_manifest),
        "frozen_hashes_verified": True,
        "model_id": frozen["model_id"],
        "seed": frozen["seed"],
        "framing_notes": {
            "optimism": (
                "Validation Pass 2 headline uses validation-selected scalar t_mal under FAR <= 0.05 and is an optimistic development estimate per Amendment 1 (Cal_R-selected t_mal is reported alongside for shift transparency)."
                if args.threshold_mode == "select_on_split"
                else "Frozen test partition scored once with fixed validation-selected t_mal."
            ),
            "citations": "Live greedy 1e-6 citations verify exact provenance copying from CITABLE_EXACT, distinguishing observed facts from inferred token-0 class explanations (not proof of causal reasoning); truncated/unparsed outputs count as failures.",
            "no_candidate_switching": "T41_MA_R1 is fixed as the declared collaborative candidate regardless of comparator ordering.",
        },
        "systems": systems_report,
        "standalone_roles_argmax": standalone_roles,
        "paired_comparisons_vs_T41_MA_R1": paired_vs_ma,
        "paired_comparisons_vs_T41_B3_recalibrated": paired_vs_b3,
        "fa_diff_bootstrap_at_matched_recall": fa_diff_boot,
        "e4_exact_1e6_provenance_citations": e4_provenance,
        "cost_accounting": cost_accounting,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    rep_path = args.output_dir / f"report_{args.split}.json"
    rep_path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    # Save per-case headline predictions for exact pooled 4-test-split relay-clustered bootstrap
    preds_path = args.output_dir / f"headline_predictions_{args.split}.jsonl"
    tmp_p = preds_path.with_suffix(".jsonl.tmp")
    with tmp_p.open("w", encoding="utf-8") as fh:
        for i, cid in enumerate(case_ids):
            fh.write(json.dumps({
                "split": args.split,
                "case_id": cid,
                "relay": str(groups[i]),
                "y_int": int(y_int[i]),
                "detailed_label": str(detailed[i]),
                "preds": {k: int(v[i]) for k, v in headline_preds.items()},
            }) + "\n")
    tmp_p.replace(preds_path)

    if args.threshold_mode == "select_on_split":
        thr_path = args.output_dir / f"selected_thresholds_{args.split}.json"
        thr_path.write_text(json.dumps(selected_thresholds_out, indent=1) + "\n", encoding="utf-8")

    print(f"=== T41 EVALUATION REPORT ({args.split}, {len(case_ids)} windows, {len(split_relay_set)} relays) ===")
    for sys_name in ("B1_threshold", "B2_RF_142", "B2_RF_summary_matched_142", "B2_RF_strong_142", "B2_RF_177", "B2_RF_summary_matched_177", "B2_RF_strong_177", "T41_B3_raw", "T41_B3_recalibrated", "T41_MA_R1"):
        h = systems_report[sys_name]["headline"]
        t_str = f"t={systems_report[sys_name]['headline_selection']['t_mal']}" if "headline_selection" in systems_report[sys_name] else f"cut={b1_cutoff}"
        print(f"  {sys_name:26s} ({t_str:7s}): F1={h['macro_f1']} {h['macro_f1_relay_boot_ci95']} | FA={h['benign_fa']} | MalRec={h['malicious_detected']} | UncAcc={h['uncertain_accused']}")
    print("E4 Provenance (1e-6, max_new_tokens=300):")
    for t, g in e4_provenance.items():
        print(f"  {t:14s}: {g['all_citations_verified_1e6']} (trunc={g['truncated']}, parsed={g['per_citation_verified_1e6_parsed_context']})")
    print("Paired vs T41_MA_R1:")
    for k, v in paired_vs_ma.items():
        print(f"  {k:46s}: dF1={v['relay_bootstrap']['f1_diff']:+.4f} {v['relay_bootstrap']['f1_ci95']} | McNemar p={v['mcnemar']['p_raw']} (Holm={v['mcnemar'].get('p_holm', '-')})")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase", choices=("infer", "score"), required=True)
    ap.add_argument("--split", choices=SPLITS, required=True)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--frozen-manifest", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--freeze-record", type=Path, default=None, help="Required T13 freeze manifest JSON when --split is any test partition")
    # infer args
    ap.add_argument("--task", choices=(*ROLES, "single_agent"), default=None)
    ap.add_argument("--eval-batch", type=int, default=32)
    ap.add_argument("--gen-sample-n", type=int, default=60)
    ap.add_argument("--gen-seed", type=int, default=630)
    ap.add_argument("--max-new-tokens", type=int, default=300)
    # score args
    ap.add_argument("--threshold-mode", choices=("select_on_split", "fixed_from_json"), default="select_on_split")
    ap.add_argument("--thresholds-json", type=Path, default=None)
    args = ap.parse_args()

    if args.phase == "infer":
        if not args.task:
            raise ValueError("--task is required for --phase infer")
        run_infer_phase(args)
    else:
        run_score_phase(args)


if __name__ == "__main__":
    main()
