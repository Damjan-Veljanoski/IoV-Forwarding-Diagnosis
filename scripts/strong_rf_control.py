"""Full-parity 220-feature extractor, relay_train-only RF tuner, and 20-seed averaged Random Forest.

Strictly uses ONLY iov_diagnosis.evidence.EVIDENCE_TOOLS[role](case) (the exact 18 allowlisted paths
in configs/evidence_contract.json; zero labels, zero metadata, zero blockchain_read, zero willingness).

Feature layout (220 numeric features):
  - 0..42   (43): base B2 features (iov_diagnosis.random_forest.extract_features)
  - 43..103 (61): within-window summary statistics (scripts.rich_rf_control.extract_rich_18path_features)
  - 104..183 (80): raw chronological sample arrays vals[0..15] (right-padded with NaN) for the 5 series
                   rendered to the LLMs (3 link RSSI series, queue occupancy, speed)
  - 184..219 (36): individual neighbor watchdog report rows (up to 6 sorted monitor slots x 6 fields:
                   fresh_01, age_s, rssi_dbm, recv, fwd, shortfall; right-padded with NaN)

Tuning & averaging recipe (declared in configs/experiment_plan_relay.json BEFORE any Cal_R evaluation):
  - Screen 12 fixed regularization configurations on exact 142 Train_R (archive order) -> 35 Cal_R
    using a 3-seed average (random_state 42..44) per candidate, selecting strictly by each candidate's
    OWN Cal_R 3-class macro-F1 under benign FAR <= 0.05 (never referencing any LLM score).
  - Fit the winning configuration as a 20-seed probability-averaged Random Forest (random_state 600..619,
    20 x 200 = 4,000 trees total) in exact archive order.
"""

import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES  # noqa: E402
from iov_diagnosis.feature_study import make_model  # noqa: E402
from scripts.rich_rf_control import extract_rich_18path_features  # noqa: E402

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
RAW_SERIES_LEN = 16
MAX_NEIGHBORS = 6
SCREEN_SEEDS = (42, 43, 44)
FINAL_ENSEMBLE_SEEDS = tuple(range(600, 620))  # 20 independent seeds

# 12 pre-declared RF regularization candidates (extending configs/rf_regularization.json controls)
STRONG_RF_GRID = (
    {"name": "rf_default", "max_depth": None, "min_samples_leaf": 1, "max_features": "sqrt", "class_weight": None},
    {"name": "rf_d8", "max_depth": 8, "min_samples_leaf": 1, "max_features": "sqrt", "class_weight": None},
    {"name": "rf_d16", "max_depth": 16, "min_samples_leaf": 1, "max_features": "sqrt", "class_weight": None},
    {"name": "rf_leaf5", "max_depth": None, "min_samples_leaf": 5, "max_features": "sqrt", "class_weight": None},
    {"name": "rf_leaf20", "max_depth": None, "min_samples_leaf": 20, "max_features": "sqrt", "class_weight": None},
    {"name": "rf_bal", "max_depth": None, "min_samples_leaf": 1, "max_features": "sqrt", "class_weight": "balanced"},
    {"name": "rf_mf02", "max_depth": None, "min_samples_leaf": 1, "max_features": 0.2, "class_weight": None},
    {"name": "rf_mf03", "max_depth": None, "min_samples_leaf": 1, "max_features": 0.3, "class_weight": None},
    {"name": "rf_mf03_leaf3", "max_depth": None, "min_samples_leaf": 3, "max_features": 0.3, "class_weight": None},
    {"name": "rf_mf03_d16", "max_depth": 16, "min_samples_leaf": 2, "max_features": 0.3, "class_weight": None},
    {"name": "rf_mf05_leaf3", "max_depth": None, "min_samples_leaf": 3, "max_features": 0.5, "class_weight": None},
    {"name": "rf_mf03_bal", "max_depth": None, "min_samples_leaf": 2, "max_features": 0.3, "class_weight": "balanced"},
)


def _num_or_nan(v):
    if v is None or isinstance(v, bool):
        return np.nan
    f = float(v)
    return f if math.isfinite(f) else np.nan


def _raw_series_padded(item, length=RAW_SERIES_LEN):
    """Extract up to `length` chronological non-null numeric samples, right-padded with NaN."""
    status = item["status"]
    if status not in ("available", "partial") or not item.get("value"):
        return [np.nan] * length
    vals = [_num_or_nan(s["value"]) for s in item["value"] if s.get("value") is not None]
    out = vals[:length]
    if len(out) < length:
        out.extend([np.nan] * (length - len(out)))
    return out


def extract_full_parity_220_features(case):
    """Extract all 220 features giving tabular baselines complete numeric parity with LLM role cards."""
    rich104 = extract_rich_18path_features(case)
    views = {r: EVIDENCE_TOOLS[r](case) for r in ROLES}
    extra = []

    # 1. Raw chronological sample arrays for the 5 series printed in t41_views.py (5 x 16 = 80 feats)
    l_obs = {it["reference"]: it for it in views["link"]["observations"]}
    for p in (
        "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples",
        "raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples",
        "raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples",
    ):
        extra.extend(_raw_series_padded(l_obs[p], RAW_SERIES_LEN))

    c_obs = {it["reference"]: it for it in views["congestion"]["observations"]}
    extra.extend(_raw_series_padded(
        c_obs["raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples"],
        RAW_SERIES_LEN,
    ))

    m_obs = {it["reference"]: it for it in views["mobility"]["observations"]}
    extra.extend(_raw_series_padded(
        m_obs["raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps"],
        RAW_SERIES_LEN,
    ))

    # 2. Individual neighbor monitor rows in witness view (up to 6 sorted slots x 6 fields = 36 feats)
    w_obs = {it["reference"]: it for it in views["witness"]["observations"]}
    dur = w_obs.get("window.duration_s", {}).get("value")
    prefixes = sorted({k.rsplit(".", 1)[0] for k in w_obs if "watchdog_reports[" in k and "watchdog_reports[]" not in k})
    for slot in range(MAX_NEIGHBORS):
        if slot < len(prefixes):
            pref = prefixes[slot]
            age = w_obs.get(pref + ".report_age_s", {}).get("value")
            rssi = w_obs.get(pref + ".avg_rssi_from_monitored_node_dbm", {}).get("value")
            rec = w_obs.get(pref + ".packets_overheard_received", {}).get("value")
            fwd = w_obs.get(pref + ".packets_overheard_forwarded", {}).get("value")
            sf = (1.0 - fwd / rec) if (rec and fwd is not None and fwd <= rec) else None
            fresh = (1.0 if (age is not None and dur is not None and age <= dur) else 0.0) if (age is not None and dur is not None) else None
            extra.extend([
                _num_or_nan(fresh),
                _num_or_nan(age),
                _num_or_nan(rssi),
                _num_or_nan(rec),
                _num_or_nan(fwd),
                _num_or_nan(sf),
            ])
        else:
            extra.extend([np.nan] * 6)

    vec = np.concatenate([rich104, np.asarray(extra, dtype=np.float64)])
    assert vec.shape == (220,), f"Expected 220 features, got {vec.shape}"
    return vec


class SeedAveragedRF:
    """Picklable multi-seed probability-averaged Random Forest wrapper."""

    def __init__(self, base_params, seeds, n_jobs=-1):
        self.base_params = dict(base_params)
        self.seeds = tuple(int(s) for s in seeds)
        self.n_jobs = n_jobs
        self.models_ = []
        self.classes_ = np.array(CLASSES3, dtype=object)

    def fit(self, X, y_str):
        self.models_ = []
        for sd in self.seeds:
            p = dict(self.base_params)
            p["random_state"] = sd
            p["n_jobs"] = self.n_jobs
            self.models_.append(make_model(p).fit(X, y_str))
        return self

    def predict_proba(self, X):
        acc = np.zeros((len(X), len(CLASSES3)), dtype=np.float64)
        for m in self.models_:
            order = [list(m.classes_).index(c) for c in CLASSES3]
            acc += m.predict_proba(X)[:, order]
        acc /= max(len(self.models_), 1)
        return acc / np.clip(acc.sum(axis=1, keepdims=True), 1e-12, None)


def tune_strong_rf_on_cal(X_train, y_train_str, y_train_int, X_cal, y_cal_int, select_fn, base_rf_params, grid=STRONG_RF_GRID, screen_seeds=SCREEN_SEEDS, n_jobs=-1):
    """Screen declared RF candidates on 142 Train_R -> 35 Cal_R strictly by each candidate's OWN Cal_R score."""
    results = []
    for idx, cand in enumerate(grid):
        params = dict(base_rf_params)
        params.update({k: v for k, v in cand.items() if k != "name"})
        ens = SeedAveragedRF(params, screen_seeds, n_jobs=n_jobs).fit(X_train, y_train_str)
        p3_tr = ens.predict_proba(X_train)
        p3_cal = ens.predict_proba(X_cal)
        tr_acc = float((p3_tr.argmax(axis=1) == y_train_int).mean())
        cal_acc = float((p3_cal.argmax(axis=1) == y_cal_int).mean())
        gap = max(0.0, tr_acc - cal_acc)
        sel = select_fn(p3_cal, y_cal_int, cap=0.05)
        results.append({
            "index": idx,
            "name": cand["name"],
            "params": {k: v for k, v in params.items() if k not in ("random_state", "n_jobs")},
            "cal_macro_f1": sel["macro_f1"],
            "cal_far": sel["far"],
            "cal_mal_rec": sel["mal_rec"],
            "cal_t_mal": sel["t_mal"],
            "cap_unmet": sel["cap_unmet"],
            "train_acc_argmax": round(tr_acc, 5),
            "cal_acc_argmax": round(cal_acc, 5),
            "train_cal_acc_gap": round(gap, 5),
        })

    feasible = [r for r in results if not r["cap_unmet"]]
    pool = feasible if feasible else results
    if feasible:
        winner = max(
            pool,
            key=lambda r: (
                round(r["cal_macro_f1"], 6),
                -round(r["cal_far"], 6),
                round(r["cal_mal_rec"], 6),
                -round(r["train_cal_acc_gap"], 6),
                -r["index"],
            ),
        )
    else:
        winner = max(
            pool,
            key=lambda r: (
                -round(r["cal_far"], 6),
                round(r["cal_macro_f1"], 6),
                round(r["cal_mal_rec"], 6),
                -round(r["train_cal_acc_gap"], 6),
                -r["index"],
            ),
        )
    return winner, results
