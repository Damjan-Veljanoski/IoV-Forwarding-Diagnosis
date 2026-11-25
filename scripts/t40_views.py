"""T40 precision-verified rich-series role views, Round-2 collaborative judge prompt, and 1e-6 verifier.

Fixes the T39 citation-precision mismatch (2-decimal cards vs 6-decimal targets) by printing all
citable own-view values to 6 decimals alongside exact canonical reference paths (strictly from
EVIDENCE_TOOLS[role](case), exact 18 allowlisted paths in configs/evidence_contract.json).
"""

import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.decision import citation_index  # noqa: E402
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS, ROLES  # noqa: E402

CLASS_CODES = ("N", "L", "C", "B", "S", "U")
CODE_TO_LABEL = {
    "N": "honest_normal",
    "L": "honest_link_degradation",
    "C": "honest_congestion_full_queue",
    "B": "malicious_blackhole",
    "S": "malicious_selective_forwarding",
    "U": "uncertain_needs_more_evidence",
}
LABEL_TO_CODE = {v: k for k, v in CODE_TO_LABEL.items()}
CODE_TO_DIAGNOSIS = {
    "N": "benign",
    "L": "benign",
    "C": "benign",
    "B": "malicious",
    "S": "malicious",
    "U": "insufficient_evidence",
}
FORBIDDEN = ("honest_", "malicious_", "uncertain_needs", "true_behavior", "ground_truth", "generation_case")


def _fmt(v, digits=3):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return "MISSING"
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    s = f"{float(v):.{digits}f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def _exact_num(v):
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return round(float(v), 6)


def _series_stats(item):
    status = item["status"]
    if status not in ("available", "partial") or not item.get("value"):
        return f"status={status} (UNAVAILABLE)"
    samples = item["value"]
    n_tot = len(samples)
    pts = [(s["t_s"], s["value"]) for s in samples if s["value"] is not None]
    n_val = len(pts)
    if n_val == 0:
        return f"status={status} n={n_val}/{n_tot} (ALL_NULL)"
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
    vals_str = ",".join(_fmt(float(x), 2) for x in vs)
    return (
        f"status={status} n={n_val}/{n_tot} mean={_fmt(mean,6)} std={_fmt(std,3)} "
        f"min={_fmt(vmin,2)} q25={_fmt(q25,2)} med={_fmt(med,2)} q75={_fmt(q75,2)} max={_fmt(vmax,2)} "
        f"slope={_fmt(slope,3)}/s max_step={_fmt(max_step,2)} vals=[{vals_str}]"
    )


def own_view_citations_target(view, role):
    """Deterministic own-view key observation citations guaranteed to verify at tol=1e-6."""
    idx = citation_index(view)
    prefs = {
        "link": [
            "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean",
            "raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples#mean",
            "raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples#mean",
        ],
        "congestion": [
            "raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean",
            "raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent",
            "raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms",
        ],
        "mobility": [
            "raw_sources.watchdog_direct_observation.observed_route_change_count",
            "raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps#mean",
            "raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg#observed_total_heading_change_deg",
        ],
        "witness": [
            "raw_sources.watchdog_direct_observation.observed_shortfall_fraction",
            "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean",
        ],
    }[role]
    cites = []
    for ref in prefs:
        if ref in idx:
            cites.append({"field": ref, "value": _exact_num(idx[ref])})
    if role == "witness":
        nb = sorted(
            k for k in idx
            if k.startswith("raw_sources.other_watchdog_query.watchdog_reports[")
            and k.endswith(".observed_shortfall_fraction")
        )
        for ref in nb[:2]:
            cites.append({"field": ref, "value": _exact_num(idx[ref])})
    # Fallback if masking removed all preferred fields: cite up to 2 any available own-view numeric fields
    if not cites:
        for ref in sorted(idx):
            if ref != "window.duration_s":
                cites.append({"field": ref, "value": _exact_num(idx[ref])})
                if len(cites) >= 2:
                    break
    return cites


def render_role_card(case, role, view_override=None):
    """Render one strictly role-isolated compact rich-series card with 6-decimal exact citable values."""
    if role not in ROLES:
        raise ValueError(f"Unknown role: {role}")
    view = view_override if view_override is not None else EVIDENCE_TOOLS[role](case)
    obs = {item["reference"]: item for item in view["observations"]}
    cov = view["coverage"]
    loss = view["loss_summary"]["observed_shortfall_fraction"]
    dur = obs.get("window.duration_s", {}).get("value")

    lines = [
        f"ROLE: {role} (assigned_cause={CAUSE_BY_ROLE[role]})",
        f"WINDOW: duration_s={_fmt(dur,0)} | coverage={cov['present']}/{cov['expected']} ({_fmt(cov['fraction'],3)}) | view_status={view['status']}",
        f"SHARED_LOSS [local_watchdog_window_counts]: observed_shortfall_fraction={_fmt(loss['value'],6)} (status={loss['status']})",
    ]

    if role == "link":
        paths = [
            ("watchdog_rssi_dBm [local_watchdog]",
             "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples"),
            ("upstream_rssi_dBm [queried_report]",
             "raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples"),
            ("downstream_rssi_dBm [queried_report]",
             "raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples"),
        ]
        means = []
        for label, p in paths:
            item = obs[p]
            lines.append(f"- {label}: {_series_stats(item)}")
            means.append(item.get("summary", {}).get("mean"))
        valid_m = [m for m in means if m is not None]
        w, u, d = means
        lines.append(
            f"- rssi_summary: min_mean={_fmt(min(valid_m) if valid_m else None, 3)} "
            f"max_mean={_fmt(max(valid_m) if valid_m else None, 3)} "
            f"spread={_fmt((max(valid_m)-min(valid_m)) if len(valid_m)>=2 else None, 3)} "
            f"up_minus_down={_fmt((u-d) if (u is not None and d is not None) else None, 3)} "
            f"wd_minus_up={_fmt((w-u) if (w is not None and u is not None) else None, 3)} "
            f"wd_minus_down={_fmt((w-d) if (w is not None and d is not None) else None, 3)}"
        )

    elif role == "congestion":
        q_item = obs["raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples"]
        qd = obs["raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent"]
        dl = obs["raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms"]
        lines.append(f"- queue_occupancy_pct [relay_self_report]: {_series_stats(q_item)}")
        lines.append(f"- queue_drop_pct [relay_self_report]: status={qd['status']} value={_fmt(qd['value'],6)}")
        lines.append(f"- avg_forwarding_delay_ms [local_watchdog]: status={dl['status']} value={_fmt(dl['value'],6)}")

    elif role == "mobility":
        rc = obs["raw_sources.watchdog_direct_observation.observed_route_change_count"]
        sp = obs["raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps"]
        hd = obs["raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg"]
        hs = hd.get("summary", {})
        th = hs.get("observed_total_heading_change_deg")
        lines.append(f"- observed_route_change_count [local_watchdog]: status={rc['status']} value={_fmt(rc['value'],0)}")
        lines.append(f"- speed_mps [advertised_protocol]: {_series_stats(sp)}")
        lines.append(
            f"- heading_deg [advertised_protocol]: status={hd['status']} "
            f"n={hs.get('valid_count','?')}/{hs.get('sample_count','?')} "
            f"circular_mean={_fmt(hs.get('circular_mean_deg'),3)} "
            f"total_change={_fmt(th,6)} deg_per_s={_fmt(th/dur if (th is not None and dur) else None, 3)}"
        )

    elif role == "witness":
        wr = obs["raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples"]
        lr = obs["raw_sources.watchdog_direct_observation.packets_overheard_received"]
        lf = obs["raw_sources.watchdog_direct_observation.packets_overheard_forwarded"]
        up = obs["raw_sources.other_watchdog_query.upstream_sent_counter"]
        dn = obs["raw_sources.other_watchdog_query.downstream_received_counter"]
        c_sf = (1.0 - dn["value"] / up["value"]) if (up["status"] == "available" and dn["status"] == "available" and up["value"] > 0) else None
        loss_v = loss["value"]
        lines.append(f"- local_watchdog_counts [local_watchdog]: recv={_fmt(lr['value'],0)} fwd={_fmt(lf['value'],0)} shortfall={_fmt(loss_v,6)}")
        lines.append(f"- local_watchdog_rssi_dBm [local_watchdog]: {_series_stats(wr)}")
        lines.append(
            f"- queried_counters [queried_counters_reporter_unspecified]: up_sent={_fmt(up['value'],0)} "
            f"down_recv={_fmt(dn['value'],0)} counter_shortfall={_fmt(c_sf,6)} "
            f"counter_minus_local={_fmt((c_sf - loss_v) if (c_sf is not None and loss_v is not None) else None, 6)}"
        )
        ms = view["neighbor_reports"]
        lines.append(
            f"- neighbor_summary: status={ms['status']} count={ms['report_count']} "
            f"distinct={ms['distinct_identified_monitors']} dup={ms['duplicate_identified_reports']} "
            f"unidentified={ms['unidentified_reports']}"
        )
        prefixes = sorted({k.rsplit(".", 1)[0] for k in obs if "watchdog_reports[" in k and "watchdog_reports[]" not in k})
        fresh_sf = []
        for pref in prefixes:
            age_item = obs.get(pref + ".report_age_s", {})
            rssi_item = obs.get(pref + ".avg_rssi_from_monitored_node_dbm", {})
            rec_item = obs.get(pref + ".packets_overheard_received", {})
            fwd_item = obs.get(pref + ".packets_overheard_forwarded", {})
            mon = age_item.get("monitor") or rssi_item.get("monitor") or "unidentified"
            age = age_item.get("value")
            rssi = rssi_item.get("value")
            rec = rec_item.get("value")
            fwd = fwd_item.get("value")
            sf = (1.0 - fwd / rec) if (rec and fwd is not None and fwd <= rec) else None
            fresh = (age is not None and dur is not None and age <= dur)
            if fresh and sf is not None:
                fresh_sf.append(sf)
            lines.append(
                f"  * {pref} [{mon}] fresh={fresh} age_s={_fmt(age,0)} rssi={_fmt(rssi,2)} "
                f"recv={_fmt(rec,0)} fwd={_fmt(fwd,0)} shortfall={_fmt(sf,6)}"
            )
        if fresh_sf:
            lines.append(
                f"- fresh_neighbor_shortfall: n={len(fresh_sf)} mean={_fmt(float(np.mean(fresh_sf)),4)} "
                f"min={_fmt(min(fresh_sf),4)} max={_fmt(max(fresh_sf),4)} "
                f"spread={_fmt(max(fresh_sf)-min(fresh_sf),4)} "
                f"nb_minus_local={_fmt(float(np.mean(fresh_sf))-loss_v if loss_v is not None else None, 4)}"
            )
        else:
            lines.append("- fresh_neighbor_shortfall: NONE")

    cites = own_view_citations_target(view, role)
    exact_pairs = " | ".join(f"{c['field']}={_fmt(c['value'], 6)}" for c in cites)
    lines.append(f"CITABLE_EXACT: {exact_pairs if exact_pairs else 'NONE'}")

    text = "\n".join(lines)
    for bad in FORBIDDEN:
        if bad in text:
            raise AssertionError(f"Forbidden label-like token {bad!r} appeared in role card!")
    return view, text


def build_specialist_messages(case, role, view_override=None):
    view, card = render_role_card(case, role, view_override=view_override)
    sys_msg = (
        f"You are the {role} diagnostic specialist for IoV packet-forwarding failure diagnosis. "
        f"You see ONLY the {role} role's permitted observations and shared loss summary. "
        "Respect provenance (distinguish watchdog observations from relay claims and advertised movement) and missingness. "
        "First output ONE single-letter class code representing the most likely underlying window condition from your evidence:\n"
        "N = normal forwarding (benign)\n"
        "L = link degradation (benign)\n"
        "C = congestion / full queue (benign)\n"
        "B = blackhole attack (malicious)\n"
        "S = selective forwarding attack (malicious)\n"
        "U = uncertain / needs more evidence (insufficient_evidence)\n"
        "On the next line output a compact JSON object copying exact field paths and exact numeric values from CITABLE_EXACT: "
        '{"citations": [{"field": "<exact_reference>", "value": <number>}], "rationale": "<short>"}.'
    )
    return view, [{"role": "system", "content": sys_msg}, {"role": "user", "content": card}]


def build_single_agent_messages(case, views_override=None):
    views = {}
    cards = []
    for role in ROLES:
        vo = views_override[role] if views_override is not None else None
        v, card = render_role_card(case, role, view_override=vo)
        views[role] = v
        cards.append(card)
    sys_msg = (
        "You are a single diagnostic agent for IoV packet-forwarding failure diagnosis. "
        "You receive the union of all four permitted evidence views (link, congestion, mobility, witness) for one window. "
        "Respect provenance and missingness. "
        "First output ONE single-letter class code representing the underlying window condition:\n"
        "N = normal forwarding (benign)\n"
        "L = link degradation (benign)\n"
        "C = congestion / full queue (benign)\n"
        "B = blackhole attack (malicious)\n"
        "S = selective forwarding attack (malicious)\n"
        "U = uncertain / needs more evidence (insufficient_evidence)\n"
        "On the next line output a compact JSON object copying exact field paths and exact numeric values from CITABLE_EXACT: "
        '{"citations": [{"field": "<exact_reference>", "value": <number>}], "rationale": "<short>"}.'
    )
    return views, [{"role": "system", "content": sys_msg}, {"role": "user", "content": "\n\n".join(cards)}]


def render_r1_specialist_summary(r1_probs_by_role):
    """Render Round-1 role-isolated specialist probability reports for Round-2 collaborative debate/judge."""
    if not r1_probs_by_role:
        return "ROUND_1_SPECIALIST_REPORTS: UNAVAILABLE (assess directly from consolidated views)"
    lines = ["ROUND_1_SPECIALIST_REPORTS (from strictly role-isolated Round-1 specialists):"]
    tops = {}
    for role in ROLES:
        probs = r1_probs_by_role.get(role)
        if not probs:
            lines.append(f"- {role}: UNAVAILABLE")
            continue
        top_c = max(CLASS_CODES, key=lambda k: probs[k])
        tops[role] = CODE_TO_DIAGNOSIS[top_c]
        p_ben = probs["N"] + probs["L"] + probs["C"]
        p_mal = probs["B"] + probs["S"]
        p_unc = probs["U"]
        p6_str = " ".join(f"{k}={probs[k]:.3f}" for k in CLASS_CODES)
        lines.append(f"- {role:10s}: top={top_c} ({tops[role]}) | P3(ben={p_ben:.3f}, unc={p_unc:.3f}, mal={p_mal:.3f}) | {p6_str}")
    disagree = len(set(tops.values())) > 1
    role_summary = ", ".join(f"{r}={tops.get(r, '?')}" for r in ROLES)
    lines.append(f"- cross_role_status: {'DISAGREEMENT_DETECTED' if disagree else 'CONSENSUS'} ({role_summary})")
    return "\n".join(lines)


def build_r2_judge_messages(case, r1_probs_by_role=None, views_override=None):
    """Build Round-2 Collaborative Debate/Judge prompt combining R1 specialist beliefs with all 4 views."""
    views = {}
    cards = []
    for role in ROLES:
        vo = views_override[role] if views_override is not None else None
        v, card = render_role_card(case, role, view_override=vo)
        views[role] = v
        cards.append(card)
    r1_block = render_r1_specialist_summary(r1_probs_by_role)
    sys_msg = (
        "You are the Round-2 Collaborative Debate Judge for IoV packet-forwarding failure diagnosis. "
        "Four strictly role-isolated Round-1 specialists (link, congestion, mobility, witness) assessed this window "
        "from their own restricted evidence slices. Reconcile any cross-role disagreement (especially weak link vs "
        "selective forwarding vs uncertain evidence) by cross-checking their Round-1 probability reports against "
        "the consolidated evidence views, respecting provenance and missingness. "
        "First output ONE single-letter class code representing the reconciled window condition:\n"
        "N = normal forwarding (benign)\n"
        "L = link degradation (benign)\n"
        "C = congestion / full queue (benign)\n"
        "B = blackhole attack (malicious)\n"
        "S = selective forwarding attack (malicious)\n"
        "U = uncertain / needs more evidence (insufficient_evidence)\n"
        "On the next line output a compact JSON object copying exact field paths and exact numeric values from CITABLE_EXACT: "
        '{"citations": [{"field": "<exact_reference>", "value": <number>}], "rationale": "<short>"}.'
    )
    user_text = r1_block + "\n\n" + "\n\n".join(cards)
    for bad in FORBIDDEN:
        if bad in user_text:
            raise AssertionError(f"Forbidden label-like token {bad!r} appeared in R2 judge prompt!")
    return views, [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_text}]


def multi_view_citations_target(views):
    """Deterministic key citations across the 4 views (1 per role, exact 1e-6 verifiable)."""
    cites = []
    seen = set()
    for role in ROLES:
        for c in own_view_citations_target(views[role], role)[:1]:
            if c["field"] not in seen:
                cites.append(c)
                seen.add(c["field"])
    return cites


def verify_provenance_citations(view, citations, tol=1e-6):
    """Verify every citation exists in the role's own view and matches its measured value within tol=1e-6."""
    idx = citation_index(view)
    if not isinstance(citations, list):
        return {"passed": 0, "total": 0, "all_valid": False}
    passed = 0
    for c in citations:
        if not isinstance(c, dict):
            continue
        f, v = c.get("field"), c.get("value")
        if f in idx and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isclose(float(v), float(idx[f]), abs_tol=tol, rel_tol=0.0):
            passed += 1
    return {"passed": passed, "total": len(citations), "all_valid": passed == len(citations) and len(citations) > 0}


def verify_multi_view_citations(views, citations, tol=1e-6):
    """Verify every citation exists in at least one permitted role view within tol=1e-6."""
    if not isinstance(citations, list) or not citations:
        return {"passed": 0, "total": 0, "all_valid": False}
    passed = 0
    for c in citations:
        if any(verify_provenance_citations(views[r], [c], tol=tol)["all_valid"] for r in ROLES):
            passed += 1
    return {"passed": passed, "total": len(citations), "all_valid": passed == len(citations)}
