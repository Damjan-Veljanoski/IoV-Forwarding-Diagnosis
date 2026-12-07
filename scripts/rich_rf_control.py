"""Controlled Random Forest baseline using the exact same within-window series stats given to T39/T40 LLMs.

All features are computed strictly from iov_diagnosis.evidence.EVIDENCE_TOOLS[role](case)
(exact 18 allowlisted paths in configs/evidence_contract.json; zero blockchain_read, zero willingness,
zero labels/metadata). Includes both plain archive-order B2 RF and rich-feature B2 RF controls.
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
from iov_diagnosis.random_forest import extract_features  # noqa: E402


def _series_feats(item):
    """Exact 10 within-window statistics rendered in t39_views/t40_views: n_ratio, mean, std, min, q25, med, q75, max, slope, max_step."""
    status = item["status"]
    if status not in ("available", "partial") or not item.get("value"):
        return [np.nan] * 10
    samples = item["value"]
    n_tot = len(samples)
    pts = [(s["t_s"], s["value"]) for s in samples if s["value"] is not None]
    n_val = len(pts)
    if n_val == 0:
        return [0.0] + [np.nan] * 9
    ts = np.array([p[0] for p in pts], dtype=float)
    vs = np.array([p[1] for p in pts], dtype=float)
    mean = item.get("summary", {}).get("mean")
    if mean is None:
        mean = float(vs.mean())
    std = float(vs.std())
    vmin, vmax = float(vs.min()), float(vs.max())
    q25, med, q75 = [float(x) for x in np.percentile(vs, [25, 50, 75])]
    if n_val >= 2 and ts.std() > 0:
        dt = ts - ts.mean()
        slope = float(np.dot(dt, vs - float(vs.mean())) / np.dot(dt, dt))
        max_step = float(np.max(np.abs(np.diff(vs))))
    else:
        slope, max_step = 0.0, 0.0
    return [n_val / max(n_tot, 1), float(mean), std, vmin, q25, med, q75, vmax, slope, max_step]


def _num_or_nan(v):
    if v is None or isinstance(v, bool):
        return np.nan
    f = float(v)
    return f if math.isfinite(f) else np.nan


def extract_rich_18path_features(case):
    """Extract B2's 43 base features PLUS every derived within-window statistic rendered in t39/t40 role cards."""
    base = extract_features(case)
    views = {r: EVIDENCE_TOOLS[r](case) for r in ROLES}
    extra = []

    # Link role: 3 RSSI series rich stats + 6 RSSI asymmetry features
    l_obs = {it["reference"]: it for it in views["link"]["observations"]}
    rssi_paths = [
        "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples",
        "raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples",
        "raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples",
    ]
    means = []
    for p in rssi_paths:
        extra.extend(_series_feats(l_obs[p]))
        means.append(l_obs[p].get("summary", {}).get("mean"))
    valid_m = [m for m in means if m is not None]
    w, u, d = means
    extra.extend([
        min(valid_m) if valid_m else np.nan,
        max(valid_m) if valid_m else np.nan,
        (max(valid_m) - min(valid_m)) if len(valid_m) >= 2 else np.nan,
        (u - d) if (u is not None and d is not None) else np.nan,
        (w - u) if (w is not None and u is not None) else np.nan,
        (w - d) if (w is not None and d is not None) else np.nan,
    ])

    # Congestion role: queue_occupancy rich series stats
    c_obs = {it["reference"]: it for it in views["congestion"]["observations"]}
    extra.extend(_series_feats(c_obs["raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples"]))

    # Mobility role: speed rich series stats + deg_per_s
    m_obs = {it["reference"]: it for it in views["mobility"]["observations"]}
    dur = m_obs.get("window.duration_s", {}).get("value")
    extra.extend(_series_feats(m_obs["raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps"]))
    th = m_obs["raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg"].get("summary", {}).get("observed_total_heading_change_deg")
    extra.append((th / dur) if (th is not None and dur) else np.nan)

    # Witness role: counter_minus_local + fresh neighbor spread & nb_minus_local
    w_obs = {it["reference"]: it for it in views["witness"]["observations"]}
    loss_v = views["witness"]["loss_summary"]["observed_shortfall_fraction"]["value"]
    up = w_obs["raw_sources.other_watchdog_query.upstream_sent_counter"]
    dn = w_obs["raw_sources.other_watchdog_query.downstream_received_counter"]
    c_sf = (1.0 - dn["value"] / up["value"]) if (up["status"] == "available" and dn["status"] == "available" and up["value"] > 0) else None
    extra.append((c_sf - loss_v) if (c_sf is not None and loss_v is not None) else np.nan)

    prefixes = sorted({k.rsplit(".", 1)[0] for k in w_obs if "watchdog_reports[" in k and "watchdog_reports[]" not in k})
    fresh_sf = []
    for pref in prefixes:
        age = w_obs.get(pref + ".report_age_s", {}).get("value")
        rec = w_obs.get(pref + ".packets_overheard_received", {}).get("value")
        fwd = w_obs.get(pref + ".packets_overheard_forwarded", {}).get("value")
        sf = (1.0 - fwd / rec) if (rec and fwd is not None and fwd <= rec) else None
        if age is not None and dur is not None and age <= dur and sf is not None:
            fresh_sf.append(sf)
    extra.extend([
        (max(fresh_sf) - min(fresh_sf)) if fresh_sf else np.nan,
        (float(np.mean(fresh_sf)) - loss_v) if (fresh_sf and loss_v is not None) else np.nan,
        float(len(fresh_sf)),
    ])
    return np.concatenate([np.asarray(base, dtype=np.float64), np.asarray([_num_or_nan(x) for x in extra], dtype=np.float64)])
