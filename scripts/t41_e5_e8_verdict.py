"""T41 Unified Post-Test Scorer: E5 Arbiter Ablations, E8 Scenarios (S1-S6), and Pre-Registered 3-Tier Verdicts.

Strictly verifies the committed T13 freeze manifest before reading ANY test partition.
Computes:
  1. E5 Arbiter Ablation on relay_test across all 3 seeds (41, 42, 43):
       - T41_MA_R1 (learned Cal_R logistic arbiter + val-selected t_mal)
       - E5_equal_mean_prob (equal-weight 4-role probability mean + val-selected t_mal from freeze)
       - E5_majority_vote (discrete 3-class majority vote across 4 specialists; ties -> insufficient_evidence)
       - E5_asymmetric_veto (unlearned proposal-style veto: malicious iff witness=malicious and no benign role=benign)
  2. E8 Scenario Breakdown (S1-S6, using fixed relay_train thresholds from configs/scenarios_s1_s6.json)
     across relay_test and all 3 challenge splits.
  3. Exact evaluation of BOTH pre-registered 3-tier decision rules in configs/experiment_plan_relay.json:
       - primary_decision_rule: T41_MA_R1 vs B2_RF_strong_142
       - secondary_declared_rule_MA_vs_B3: T41_MA_R1 vs T41_B3_recalibrated (seed-matched pairs)
       - Supplemental reference: T41_MA_R1 vs plain proposal B2_RF_142 & B2_RF_177
     including the exact pooled non-saturated test relay-clustered bootstrap 95% CI
     (relay_test + hard_stress_test + case_heldout_test, clustered by unique (split, relay) unit).
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, iter_cases  # noqa: E402
from iov_diagnosis.decision import citation_index  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES  # noqa: E402
from scripts.t41_eval_split import (  # noqa: E402
    CLASSES3,
    CLS_TO_INT,
    apply_far_threshold_int,
    exact_mcnemar,
    fast_macro_f1,
    full_metrics_dict,
    load_jsonl_map,
    load_scoring_metadata_for_split,
    p6_to_p3,
    paired_bootstrap_f1_and_acc,
    select_far_threshold_exact,
    sha256_file,
)
from scripts.t41_views import CLASS_CODES  # noqa: E402

SCENARIO_CONFIG = ROOT / "configs/scenarios_s1_s6.json"
NON_SATURATED_SPLITS = ("relay_validation", "relay_test", "hard_stress_test", "case_heldout_test")
POOLED_NON_SAT_TEST = ("relay_test", "hard_stress_test", "case_heldout_test")
ALL_TEST_SPLITS = ("relay_test", "easy_test", "hard_stress_test", "case_heldout_test")


def assign_scenarios_s1_s6(case, detailed_label, cfg):
    """Assign Proposal Section 6.2-6.3 scenarios S1-S6 using fixed relay_train thresholds."""
    t = cfg["thresholds"]
    vl = EVIDENCE_TOOLS["link"](case)
    vc = EVIDENCE_TOOLS["congestion"](case)
    vm = EVIDENCE_TOOLS["mobility"](case)
    vw = EVIDENCE_TOOLS["witness"](case)
    il, ic, im, iw = citation_index(vl), citation_index(vc), citation_index(vm), citation_index(vw)

    qm = ic.get("raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean")
    dl = ic.get("raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms")
    rssis = [v for v in (
        il.get("raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples#mean"),
        il.get("raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples#mean"),
        il.get("raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples#mean"),
    ) if v is not None]
    min_rssi = min(rssis) if rssis else None
    sp = im.get("raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps#mean")
    rc = im.get("raw_sources.watchdog_direct_observation.observed_route_change_count")
    hd = im.get("raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg#observed_total_heading_change_deg")
    dur = iw.get("window.duration_s")
    prefs = sorted({k.rsplit(".", 1)[0] for k in iw if "watchdog_reports[" in k})
    fnb = sum(1 for p in prefs if iw.get(p + ".report_age_s") is not None and dur is not None and iw[p + ".report_age_s"] <= dur)
    w_cov = vw["coverage"]["fraction"]

    s2 = (qm is not None and qm >= t["S2_congested_queue_mean_ge"]) or (dl is not None and dl >= t["S2_congested_delay_ms_ge"])
    s3 = (sp is not None and sp >= t["S3_highway_speed_mps_ge"]) or (rc is not None and rc >= t["S3_highway_route_changes_ge"]) or (hd is not None and hd >= t["S3_highway_heading_change_deg_ge"])
    s4 = (min_rssi is not None and min_rssi <= t["S4_obstructed_min_rssi_dbm_le"])
    s5 = (fnb <= t["S5_sparse_fresh_neighbors_le"]) or (w_cov < t["S5_sparse_witness_coverage_lt"])
    s1 = not (s2 or s3 or s4 or s5)
    s6_sel = (detailed_label == "malicious_selective_forwarding") and (s2 or s4)
    s6_all_mal = detailed_label.startswith("malicious_") and (s2 or s4)

    tags = []
    if s1: tags.append("S1_normal_urban")
    if s2: tags.append("S2_congested_intersection")
    if s3: tags.append("S3_high_speed_highway")
    if s4: tags.append("S4_obstructed_channel")
    if s5: tags.append("S5_sparse_monitoring")
    if s6_sel: tags.append("S6_camouflaged_selective")
    if s6_all_mal: tags.append("S6_camouflaged_all_malicious")
    return tags


def e5_predictions_from_role_probs(infer_probs, case_ids, t_mal_mean_prob):
    """Compute E5 arbiter ablation predictions from the 4 isolated specialists' exact 6-way probs."""
    p3_roles = {}
    pred_roles = {}
    for r in ROLES:
        p6 = np.array([[infer_probs[r][c]["probs"][k] for k in CLASS_CODES] for c in case_ids], dtype=np.float64)
        p3 = p6_to_p3(p6)
        p3_roles[r] = p3
        pred_roles[r] = p3.argmax(axis=1)

    # 1. Unweighted 4-role mean probability + fixed val-selected t_mal
    p3_mean = sum(p3_roles[r] for r in ROLES) / len(ROLES)
    pred_mean_cal = apply_far_threshold_int(p3_mean, t_mal_mean_prob)
    pred_mean_arg = p3_mean.argmax(axis=1)

    # 2. Discrete majority vote across the 4 specialists (ties -> insufficient_evidence = 1)
    n = len(case_ids)
    pred_maj = np.ones(n, dtype=np.int64)
    for i in range(n):
        cnt = Counter(int(pred_roles[r][i]) for r in ROLES)
        top = cnt.most_common(2)
        if len(top) == 1 or top[0][1] > top[1][1]:
            pred_maj[i] = top[0][0]
        else:
            pred_maj[i] = 1  # tie -> abstain

    # 3. Unlearned proposal-style asymmetric veto rule:
    #    accuse malicious (2) iff witness==2 AND no benign specialist (link/congestion/mobility)==0;
    #    else benign (0) if any benign specialist==0; else insufficient_evidence (1).
    pred_veto = np.ones(n, dtype=np.int64)
    for i in range(n):
        ben_support = any(int(pred_roles[r][i]) == 0 for r in ("link", "congestion", "mobility"))
        wit_mal = (int(pred_roles["witness"][i]) == 2)
        if wit_mal and not ben_support:
            pred_veto[i] = 2
        elif ben_support:
            pred_veto[i] = 0
        else:
            pred_veto[i] = 1

    return {
        "E5_equal_mean_prob_far_cal": pred_mean_cal,
        "E5_equal_mean_prob_argmax": pred_mean_arg,
        "E5_majority_vote": pred_maj,
        "E5_asymmetric_veto": pred_veto,
    }


def load_headline_preds_jsonl(path):
    rows = [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    return rows


def evaluate_3tier_rule(rule_name, sys_a, sys_b, preds_by_seed_split, tie_band=0.002):
    """Evaluate the pre-registered 3-tier verdict rule (Established / Consistent_but_not_established / Not_supported)."""
    # Per-split seed 41 deltas on the 4 consistency splits + easy_test
    s41_splits = {}
    s41_wins = 0
    for sp in (*NON_SATURATED_SPLITS, "easy_test"):
        rows = preds_by_seed_split[41][sp]
        y = np.array([r["y_int"] for r in rows], dtype=np.int64)
        pa = np.array([r["preds"][sys_a] for r in rows], dtype=np.int64)
        pb = np.array([r["preds"][sys_b] for r in rows], dtype=np.int64)
        g = np.array([r["relay"] for r in rows])
        boot = paired_bootstrap_f1_and_acc(y, pa, pb, g, n_boot=2000, seed=630)
        mc = exact_mcnemar(y, pa, pb)
        f1a, _ = fast_macro_f1(y, pa)
        f1b, _ = fast_macro_f1(y, pb)
        df1 = round(f1a - f1b, 4)
        status = "win" if df1 > tie_band else ("loss" if df1 < -tie_band else "tie")
        if sp in NON_SATURATED_SPLITS and status == "win":
            s41_wins += 1
        s41_splits[sp] = {
            "f1_a": round(f1a, 4),
            "f1_b": round(f1b, 4),
            "delta_f1": df1,
            "status": status,
            "ci95": boot["f1_ci95"],
            "p_boot_gt_0": boot["p_boot_f1_gt_0"],
            "mcnemar_p": mc["p_raw"],
        }

    # All-3-seed check on relay_validation and relay_test
    three_seed_check = {}
    all3_ok = True
    for sp in ("relay_validation", "relay_test"):
        per_sd = {}
        for sd in (41, 42, 43):
            rows = preds_by_seed_split[sd][sp]
            y = np.array([r["y_int"] for r in rows], dtype=np.int64)
            pa = np.array([r["preds"][sys_a] for r in rows], dtype=np.int64)
            pb = np.array([r["preds"][sys_b] for r in rows], dtype=np.int64)
            f1a, _ = fast_macro_f1(y, pa)
            f1b, _ = fast_macro_f1(y, pb)
            df1 = round(f1a - f1b, 4)
            st = "win" if df1 > tie_band else ("loss" if df1 < -tie_band else "tie")
            if st != "win":
                all3_ok = False
            per_sd[f"seed_{sd}"] = {"f1_a": round(f1a, 4), "f1_b": round(f1b, 4), "delta_f1": df1, "status": st}
        three_seed_check[sp] = per_sd

    # Pooled relay-clustered bootstrap on seed 41 (3 non-saturated held-out test splits AND supplemental all-4)
    def pooled_boot(splits_tuple):
        ys, pas, pbs, gs = [], [], [], []
        for sp in splits_tuple:
            for r in preds_by_seed_split[41][sp]:
                ys.append(r["y_int"])
                pas.append(r["preds"][sys_a])
                pbs.append(r["preds"][sys_b])
                gs.append(f"{sp}::{r['relay']}")
        y = np.array(ys, dtype=np.int64)
        pa = np.array(pas, dtype=np.int64)
        pb = np.array(pbs, dtype=np.int64)
        g = np.array(gs)
        b = paired_bootstrap_f1_and_acc(y, pa, pb, g, n_boot=2000, seed=630)
        b["n_windows"] = int(len(y))
        b["n_cluster_units"] = int(len(np.unique(g)))
        b["mcnemar"] = exact_mcnemar(y, pa, pb)
        return b

    pooled_non_sat = pooled_boot(POOLED_NON_SAT_TEST)
    pooled_all4 = pooled_boot(ALL_TEST_SPLITS)

    cond1_met = (s41_wins >= 3)
    cond2_met = all3_ok
    consistency_met = cond1_met and cond2_met
    if consistency_met and pooled_non_sat["f1_ci95"][0] > 0.0:
        verdict = "Established"
    elif consistency_met:
        verdict = "Consistent_but_not_established"
    else:
        verdict = "Not_supported"

    return {
        "rule": rule_name,
        "comparison": f"{sys_a} vs {sys_b}",
        "tie_band": tie_band,
        "seed_41_per_split": s41_splits,
        "cond1_seed41_wins_of_4_non_saturated": f"{s41_wins}/4",
        "cond1_met": cond1_met,
        "cond2_all3_seeds_on_val_and_relay_test": three_seed_check,
        "cond2_met": cond2_met,
        "consistency_rule_met": consistency_met,
        "pooled_non_saturated_test_boot_seed41": pooled_non_sat,
        "pooled_all4_test_boot_seed41_supplemental": pooled_all4,
        "final_verdict": verdict,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--freeze-manifest", type=Path, required=True, help="Committed T13 freeze manifest JSON")
    ap.add_argument("--run-root", type=Path, required=True, help="Parent directory containing seed_41, seed_42, seed_43")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    args = ap.parse_args()

    freeze = json.loads(args.freeze_manifest.read_text(encoding="utf-8"))
    if freeze.get("status") != "frozen":
        raise ValueError("PROTOCOL VIOLATION: T13 freeze manifest status is not 'frozen'")

    scen_cfg = json.loads(SCENARIO_CONFIG.read_text(encoding="utf-8"))
    args.output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load headline_predictions_<split>.jsonl across all seeds & splits
    preds_by_seed_split = {41: {}, 42: {}, 43: {}}
    for sd in (41, 42, 43):
        for sp in ("relay_validation", "relay_test"):
            p = args.run_root / f"seed_{sd}" / f"eval_{sp}" / f"headline_predictions_{sp}.jsonl"
            preds_by_seed_split[sd][sp] = load_headline_preds_jsonl(p)
    for sp in ("easy_test", "hard_stress_test", "case_heldout_test"):
        p = args.run_root / "seed_41" / f"eval_{sp}" / f"headline_predictions_{sp}.jsonl"
        preds_by_seed_split[41][sp] = load_headline_preds_jsonl(p)

    # 2. Evaluate Pre-Registered 3-Tier Verdicts
    verdicts = {
        "primary_MA_vs_B2_RF_strong_142": evaluate_3tier_rule("primary_decision_rule", "T41_MA_R1", "B2_RF_strong_142", preds_by_seed_split),
        "secondary_MA_vs_T41_B3_recalibrated": evaluate_3tier_rule("secondary_declared_rule_MA_vs_B3", "T41_MA_R1", "T41_B3_recalibrated", preds_by_seed_split),
        "supplemental_MA_vs_plain_B2_RF_142": evaluate_3tier_rule("supplemental_plain_proposal_B2_142", "T41_MA_R1", "B2_RF_142", preds_by_seed_split),
        "supplemental_MA_vs_plain_B2_RF_177": evaluate_3tier_rule("supplemental_plain_proposal_B2_177", "T41_MA_R1", "B2_RF_177", preds_by_seed_split),
    }

    # 3. E5 Arbiter Ablations on relay_test across all 3 seeds (using frozen val-selected t_mal for E5_equal_mean_prob!)
    e5_report = {}
    truth_rt, relays_rt = load_scoring_metadata_for_split(args.archive, "relay_test")
    cases_rt = [c for c in iter_cases(args.archive, "relay_test") if c.status != "invalid_input"]
    cids_rt = [c.case_id for c in cases_rt]
    y_rt = np.array([CLS_TO_INT[truth_rt[c]["diagnosis"]] for c in cids_rt], dtype=np.int64)
    d_rt = np.array([truth_rt[c]["detailed_label"] for c in cids_rt])
    g_rt = np.array([relays_rt[c] for c in cids_rt])

    for sd in (41, 42, 43):
        t_mean_val = float(freeze["e5_equal_mean_prob_val_t_mal"][f"seed_{sd}"]["t_mal"])
        infer_rt = {r: load_jsonl_map(args.run_root / f"seed_{sd}" / "eval_relay_test" / "infer" / r / "probs.jsonl") for r in ROLES}
        e5_preds = e5_predictions_from_role_probs(infer_rt, cids_rt, t_mean_val)
        ma_pred = np.array([r["preds"]["T41_MA_R1"] for r in preds_by_seed_split[sd]["relay_test"]], dtype=np.int64)
        sd_res = {"T41_MA_R1_learned_arbiter": full_metrics_dict(y_rt, ma_pred, d_rt, g_rt)}
        sd_paired = {}
        for name, pr in e5_preds.items():
            sd_res[name] = full_metrics_dict(y_rt, pr, d_rt, g_rt)
            sd_paired[f"T41_MA_R1_vs_{name}"] = {
                "relay_bootstrap": paired_bootstrap_f1_and_acc(y_rt, ma_pred, pr, g_rt),
                "mcnemar": exact_mcnemar(y_rt, ma_pred, pr),
            }
        e5_report[f"seed_{sd}"] = {
            "e5_equal_mean_prob_frozen_t_mal": t_mean_val,
            "methods": sd_res,
            "paired_vs_T41_MA_R1": sd_paired,
        }

    # 4. E8 Scenario Breakdown (S1-S6) on seed 41 across all 4 test splits
    e8_report = {}
    for sp in ALL_TEST_SPLITS:
        truth_sp, relays_sp = load_scoring_metadata_for_split(args.archive, sp)
        cases_sp = [c for c in iter_cases(args.archive, sp) if c.status != "invalid_input"]
        rows_sp = preds_by_seed_split[41][sp]
        row_by_cid = {r["case_id"]: r for r in rows_sp}
        scen_to_idxs = {}
        for i, c in enumerate(cases_sp):
            tags = assign_scenarios_s1_s6(c, truth_sp[c.case_id]["detailed_label"], scen_cfg)
            for tg in tags:
                scen_to_idxs.setdefault(tg, []).append(i)
        y_sp = np.array([row_by_cid[c.case_id]["y_int"] for c in cases_sp], dtype=np.int64)
        sp_out = {}
        for tg, idxs in sorted(scen_to_idxs.items()):
            idx_arr = np.array(idxs, dtype=np.int64)
            yt = y_sp[idx_arr]
            ben = (yt == 0)
            mal = (yt == 2)
            ben_n, mal_n = int(ben.sum()), int(mal.sum())
            sys_stats = {}
            for sname in ("B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"):
                pr = np.array([row_by_cid[cases_sp[i].case_id]["preds"][sname] for i in idxs], dtype=np.int64)
                acc = float((pr == yt).mean())
                f1, _ = fast_macro_f1(yt, pr)
                fa = int(((pr == 2) & ben).sum())
                md = int(((pr == 2) & mal).sum())
                ins = int((pr == 1).sum())
                sys_stats[sname] = {
                    "accuracy": round(acc, 4),
                    "macro_f1": round(f1, 4),
                    "benign_fa": f"{fa}/{ben_n} ({100*fa/ben_n:.2f}%)" if ben_n else "n/a",
                    "mal_rec": f"{md}/{mal_n} ({100*md/mal_n:.2f}%)" if mal_n else "n/a",
                    "insufficient": f"{ins}/{len(idxs)} ({100*ins/len(idxs):.1f}%)",
                    "wrongful_ledger_loss_benign": round(fa * 0.1, 2),
                }
            sp_out[tg] = {"n_windows": len(idxs), "benign_n": ben_n, "malicious_n": mal_n, "systems": sys_stats}
        e8_report[sp] = sp_out

    out = {
        "schema": "t41_frozen_test_verdicts_e5_e8_v1",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "freeze_manifest": str(args.freeze_manifest),
        "freeze_manifest_sha256": sha256_file(args.freeze_manifest),
        "verdicts": verdicts,
        "e5_arbiter_ablation_relay_test": e5_report,
        "e8_scenario_breakdown_seed41": e8_report,
    }
    out_path = args.output_dir / "t41_final_verdicts_e5_e8.json"
    out_path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

    print("=== PRE-REGISTERED 3-TIER VERDICTS ===")
    for k, v in verdicts.items():
        p = v["pooled_non_saturated_test_boot_seed41"]
        print(f"  {k:38s}: {v['final_verdict']:30s} | s41={v['cond1_seed41_wins_of_4_non_saturated']} all3={v['cond2_met']} | pooled dF1={p['f1_diff']:+.4f} {p['f1_ci95']}")
    print("=== E5 ARBITER ABLATION (relay_test, seed 41) ===")
    for k, m in e5_report["seed_41"]["methods"].items():
        print(f"  {k:30s}: F1={m['macro_f1']:.4f} FA={m['benign_fa']:16s} Rec={m['malicious_detected']}")


if __name__ == "__main__":
    main()
