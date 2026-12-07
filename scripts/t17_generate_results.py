"""T17 Publication Results Generator: Tables, Figures, and Deterministic Worked Traces.

Reproducibly generates all T17 deliverables under artifacts/results_t17/ from the
committed sealed test artifacts (artifacts/test_frozen/), freeze manifests
(artifacts/freeze/), validation Pass 2 reports (artifacts/dev/t41_final_142_35/),
and pre-registered case-selection rules (configs/demo_case_rules.json).

All 7 tables, Figures 1-4, and deterministic worked traces (telemetry, E4 citations,
comparator verdicts, MockLedger loss) run cleanly from git-committed artifacts alone.
When local seed-41 probability files and fitted models exist under
artifacts/local/t41_final_142_35/seed_41/, the script also enriches worked traces
with exact per-specialist probabilities and generates Figure 5 (continuous FAR vs.
Attack Recall operating curves with pinned frozen validation thresholds).
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, iter_cases  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES  # noqa: E402
from iov_diagnosis.ledger import MockLedger, wrongful_loss  # noqa: E402
from scripts.t41_eval_split import CLASSES3, CLS_TO_INT, p6_to_p3  # noqa: E402
from scripts.t41_views import CLASS_CODES  # noqa: E402

TEST_ROOT = ROOT / "artifacts/test_frozen"
VAL_ROOT = ROOT / "artifacts/dev/t41_final_142_35"
LOCAL_S41 = ROOT / "artifacts/local/t41_final_142_35/seed_41"
FREEZE_MANIFEST = ROOT / "artifacts/freeze/t13_freeze_manifest.json"
DEMO_RULES_PATH = ROOT / "configs/demo_case_rules.json"
OUT_ROOT = ROOT / "artifacts/results_t17"

INT_TO_CLS = {0: "benign", 1: "insufficient_evidence", 2: "malicious"}
SYSTEM_DISPLAY = {
    "B1_threshold": "B1 Threshold",
    "B2_RF_142": "B2 Plain RF (142)",
    "B2_RF_summary_matched_142": "B2 Summary RF (142)",
    "B2_RF_strong_142": "B2 Strong RF (142)",
    "B2_RF_177": "B2 Plain RF (177)",
    "B2_RF_summary_matched_177": "B2 Summary RF (177)",
    "B2_RF_strong_177": "B2 Strong RF (177)",
    "T41_B3_raw": "B3 Single-Agent (raw)",
    "T41_B3_recalibrated": "B3 Single-Agent (cal)",
    "T41_MA_R1": "MA_R1 Multi-Agent",
}
COLORS = {
    "B1_threshold": "#8c8c8c",
    "B2_RF_142": "#4e79a7",
    "B2_RF_strong_142": "#1f4e79",
    "T41_B3_recalibrated": "#f28e2b",
    "T41_MA_R1": "#2ca02c",
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def write_csv(path: Path, headers: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def _md_cell(val) -> str:
    return str(val).replace(" | ", " ; ").replace("|", "/")


def write_md_table(path: Path, title: str, intro: str, headers: list[str], rows: list[list], notes: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {title}", "", intro, ""]
    lines.append("| " + " | ".join(_md_cell(h) for h in headers) + " |")
    lines.append("|" + "|".join("---" for _ in headers) + "|")
    for r in rows:
        lines.append("| " + " | ".join(_md_cell(x) for x in r) + " |")
    if notes:
        lines.extend(["", notes])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def compute_exact_mock_ledger_loss(headline_rows: list[dict], sys_name: str, reward_per_window: float = 1.0) -> dict:
    """Compute exact Assignment 2 Section 5.9 MockLedger wrongful reputation & payment loss in separate units."""
    ledger = MockLedger(reputation_penalty=0.1)
    events = []
    truth_benign_only = {}
    for row in headline_rows:
        cid = row["case_id"]
        pred_cls = INT_TO_CLS[int(row["preds"][sys_name])]
        ev = ledger.apply(event_id=cid, relay_id=row["relay"], diagnosis=pred_cls, reward=reward_per_window, execution_status="completed")
        events.append(ev)
        truth_benign_only[cid] = INT_TO_CLS[int(row["y_int"])]
    wl = wrongful_loss(events, truth_benign_only)
    # Also compute decided-case accuracy and malicious outcome split
    y = np.array([int(r["y_int"]) for r in headline_rows], dtype=np.int64)
    p = np.array([int(r["preds"][sys_name]) for r in headline_rows], dtype=np.int64)
    decided_mask = p != 1
    decided_n = int(decided_mask.sum())
    decided_acc = float((p[decided_mask] == y[decided_mask]).mean()) if decided_n else 0.0
    decided_correct = int((p[decided_mask] == y[decided_mask]).sum())
    mal_mask = y == 2
    mal_n = int(mal_mask.sum())
    mal_to_mal = int(((p == 2) & mal_mask).sum())
    mal_to_ben = int(((p == 0) & mal_mask).sum())
    mal_to_ins = int(((p == 1) & mal_mask).sum())
    return {
        "reputation_lost": float(wl["reputation_lost"]),
        "payment_withheld": float(wl["payment_withheld"]),
        "decided_correct": decided_correct,
        "decided_n": decided_n,
        "decided_acc_pct": round(100.0 * decided_acc, 2),
        "mal_split": f"{mal_to_mal}M/{mal_to_ben}B/{mal_to_ins}I/0F (of {mal_n})",
        "missed_detection_pct": round(100.0 * (mal_n - mal_to_mal) / mal_n, 2) if mal_n else 0.0,
    }


def load_split_report_and_preds(seed: int, split: str) -> tuple[dict, list[dict]]:
    if split == "relay_validation":
        base = VAL_ROOT / f"seed_{seed}" / "val_pass2"
    else:
        base = TEST_ROOT / f"seed_{seed}" / f"eval_{split}"
    rep = load_json(base / f"report_{split}.json")
    preds = load_jsonl(base / f"headline_predictions_{split}.jsonl")
    return rep, preds


def fmt_ci(ci: list[float], pct: bool = False) -> str:
    if pct:
        return f"[{100*ci[0]:.2f}%, {100*ci[1]:.2f}%]"
    return f"[{ci[0]:.4f}, {ci[1]:.4f}]"


def build_table1_main_relay_test(tables_dir: Path) -> dict:
    reps = {sd: load_split_report_and_preds(sd, "relay_test") for sd in (41, 42, 43)}
    sys_order = [
        "B1_threshold",
        "B2_RF_142",
        "B2_RF_summary_matched_142",
        "B2_RF_strong_142",
        "B2_RF_177",
        "B2_RF_strong_177",
        "T41_B3_recalibrated",
        "T41_MA_R1",
    ]
    headers = [
        "Method",
        "Macro-F1 (s41, 95% relay CI)",
        "3-Seed Mean +/- SD (s41/s42/s43)",
        "Per-Class F1 (B/I/M, s41)",
        "Accuracy & Decided Acc (s41)",
        "Attack Recall (95% Wilson) & Mal Split",
        "Benign FA (95% Wilson)",
        "Uncertain Accused",
        "Coverage & Insuff (Fail=0)",
        "MockLedger Loss (Rep / Pay)",
        "dF1 vs MA_R1 (s41 CI, Holm p)",
    ]
    rows = []
    rep41, preds41 = reps[41]
    paired41 = rep41["paired_comparisons_vs_T41_MA_R1"]
    summary_cache = {}
    for sname in sys_order:
        h41 = rep41["systems"][sname]["headline"]
        led41 = compute_exact_mock_ledger_loss(preds41, sname)
        f1s = [reps[sd][0]["systems"][sname]["headline"]["macro_f1"] for sd in (41, 42, 43)]
        if sname.startswith("T41_"):
            m_sd = f"{statistics.mean(f1s):.4f} +/- {statistics.pstdev(f1s):.4f} ({f1s[0]:.4f}/{f1s[1]:.4f}/{f1s[2]:.4f})"
        else:
            m_sd = f"{f1s[0]:.4f} (deterministic)"
        pc = h41["per_class_f1_b_i_m"]
        if sname == "T41_MA_R1":
            p_str = "Reference"
        else:
            pk = f"T41_MA_R1_vs_{sname}"
            pr = paired41[pk]
            hp = pr["mcnemar"].get("p_holm")
            hp_s = f"{hp:.4f}" if isinstance(hp, (int, float)) else "n/a"
            p_str = f"{-pr['relay_bootstrap']['f1_diff']:+.4f} (MA-sys {pr['relay_bootstrap']['f1_diff']:+.4f} {fmt_ci(pr['relay_bootstrap']['f1_ci95'])}, Holm p={hp_s})"
        rows.append([
            SYSTEM_DISPLAY[sname],
            f"{h41['macro_f1']:.4f} {fmt_ci(h41['macro_f1_relay_boot_ci95'])}",
            m_sd,
            f"{pc[0]:.3f}/{pc[1]:.3f}/{pc[2]:.3f}",
            f"{h41['accuracy']} | Dec: {led41['decided_correct']}/{led41['decided_n']} ({led41['decided_acc_pct']:.2f}%)",
            f"{h41['malicious_detected']} {fmt_ci(h41['mal_rec_wilson_ci95'], True)} | {led41['mal_split']}",
            f"{h41['benign_fa']} {fmt_ci(h41['far_wilson_ci95'], True)}",
            h41["uncertain_accused"],
            f"Cov {h41['coverage']} | Ins {h41['insufficient_outputs']} | Fail {h41['execution_failures']}",
            f"{led41['reputation_lost']:.1f} rep / {led41['payment_withheld']:.0f} pay",
            p_str,
        ])
        summary_cache[sname] = {"h41": h41, "led41": led41, "f1s": f1s}

    write_csv(tables_dir / "table1_main_relay_test.csv", headers, rows)
    write_md_table(
        tables_dir / "table1_main_relay_test.md",
        "Table 1: Sealed Main Test (`relay_test`, n=1,370 windows, 38 unseen relays)",
        "Frozen evaluation (`Slurm Job 1036`, freeze commit `c6fc435`, locked validation thresholds under `FAR <= 5%`, `0/1,370` execution failures). Primary seed `41` was fixed prior to validation; 3-seed `mean +/- std` (`41, 42, 43`) is reported for all neural systems. `MockLedger` reports wrongful reputation loss (`0.1` rep/accusation, capped at `1.0`/relay) and wrongful withheld payment (`1.0` reward unit/window) on truly benign windows in separate units.",
        headers,
        rows,
        notes="Note: On `relay_test`, `T41_MA_R1` beats `B2_RF_strong_142` (`0.9303`) and plain `B2_RF_142` (`0.9331`) on 3/3 seeds, and beats `T41_B3_recalibrated` on 3-seed mean (`0.9407` vs `0.9375`) and 2/3 seeds (winning `seed 41` `+0.0024` and `seed 43` `+0.0104 [+0.0008, +0.0211]`; losing `seed 42` `-0.0032`). Trade-off: `T41_B3_recalibrated` achieves slightly lower benign FA (`1.45%-1.74%` vs `1.88%-2.32%`), whereas `T41_MA_R1` accuses fewer uncertain windows (`4.27%-5.56%` vs `5.98%-7.69%`).",
    )
    return summary_cache


def build_table2_splits_and_verdicts(tables_dir: Path) -> None:
    splits = [
        ("relay_validation", "Dev Ref (Amendment 1)"),
        ("relay_test", "Sealed Main Test"),
        ("easy_test", "Sealed Challenge (Easy)"),
        ("hard_stress_test", "Sealed Challenge (Hard Stress)"),
        ("case_heldout_test", "Sealed Challenge (Case Held-Out)"),
    ]
    sys_list = ["B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]
    headers = [
        "Split (n, relays)",
        "Role",
        "Method",
        "Macro-F1 (95% relay CI)",
        "Accuracy & Decided Acc",
        "Attack Recall (Missed%)",
        "Benign FA (95% Wilson)",
        "Uncertain Accused",
        "Abstention (Insuff)",
        "MockLedger (Rep / Pay)",
    ]
    rows = []
    for sp, role in splits:
        rep, preds = load_split_report_and_preds(41, sp)
        sp_lbl = f"{sp} ({rep['n_windows']}, {rep['n_relays']}r)"
        for sname in sys_list:
            h = rep["systems"][sname]["headline"]
            led = compute_exact_mock_ledger_loss(preds, sname)
            rows.append([
                sp_lbl,
                role,
                SYSTEM_DISPLAY[sname],
                f"{h['macro_f1']:.4f} {fmt_ci(h['macro_f1_relay_boot_ci95'])}",
                f"{h['accuracy']} | Dec {led['decided_acc_pct']:.2f}%",
                f"{h['malicious_detected']} (miss {led['missed_detection_pct']:.1f}%)",
                f"{h['benign_fa']} {fmt_ci(h['far_wilson_ci95'], True)}",
                h["uncertain_accused"],
                h["insufficient_outputs"],
                f"{led['reputation_lost']:.1f} rep / {led['payment_withheld']:.0f} pay",
            ])

    write_csv(tables_dir / "table2a_all_splits_seed41.csv", headers, rows)
    write_md_table(
        tables_dir / "table2a_all_splits_seed41.md",
        "Table 2a: All Partitions Reported Separately (Fixed Primary Seed 41)",
        "Each partition is scored independently under locked validation thresholds (`c6fc435`). `relay_validation` is an optimistic Amendment 1 development reference; all four test partitions were evaluated once under freeze.",
        headers,
        rows,
    )

    # Table 2b: Pre-registered 3-tier verdicts
    vv = load_json(TEST_ROOT / "final_verdicts/t41_final_verdicts_e5_e8.json")["verdicts"]
    v_headers = [
        "Decision Rule",
        "Comparison (A vs B)",
        "s41 Wins (Non-Sat / 4)",
        "All-3 Seeds (Val & Test)",
        "s41 Per-Split dF1 (val / test / hard / heldout | easy)",
        "Pooled 3 Non-Sat Test dF1 (95% CI, n=2,870, 494 clusters)",
        "Pooled All-4 Test dF1 (95% CI, n=3,370)",
        "Final Verdict",
    ]
    v_rows = []
    for rk, rv in vv.items():
        sp_d = rv["seed_41_per_split"]
        per_s = (
            f"{sp_d['relay_validation']['delta_f1']:+.4f} / "
            f"{sp_d['relay_test']['delta_f1']:+.4f} / "
            f"{sp_d['hard_stress_test']['delta_f1']:+.4f} / "
            f"{sp_d['case_heldout_test']['delta_f1']:+.4f} | "
            f"{sp_d['easy_test']['delta_f1']:+.4f}"
        )
        p3 = rv["pooled_non_saturated_test_boot_seed41"]
        p4 = rv["pooled_all4_test_boot_seed41_supplemental"]
        v_rows.append([
            rv["rule"],
            rv["comparison"],
            rv["cond1_seed41_wins_of_4_non_saturated"],
            str(rv["cond2_met"]),
            per_s,
            f"{p3['f1_diff']:+.4f} {fmt_ci(p3['f1_ci95'])} (McNemar p={p3['mcnemar']['p_raw']:.2e})",
            f"{p4['f1_diff']:+.4f} {fmt_ci(p4['f1_ci95'])}",
            f"**{rv['final_verdict']}**",
        ])
    write_csv(tables_dir / "table2b_preregistered_verdicts.csv", v_headers, v_rows)
    write_md_table(
        tables_dir / "table2b_preregistered_verdicts.md",
        "Table 2b: Pre-Registered 3-Tier Decision Rule Verdicts",
        "Exact evaluation of the pre-registered 3-tier decision rules locked in `configs/experiment_plan_relay.json` (`c6fc435`) before opening any test split. Tie band `|dF1| <= 0.002`; pooled bootstrap clusters by unique `(split, relay)` unit (`n_boot = 2,000`).",
        v_headers,
        v_rows,
    )


def build_table3_confusion_and_detailed_labels(tables_dir: Path) -> None:
    splits = ["relay_test", "hard_stress_test", "case_heldout_test"]
    sys_list = ["B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]
    c_headers = ["Split", "Method", "True Class (n)", "Pred Benign", "Pred Insuff", "Pred Malicious", "Pred Failed", "Precision", "Recall", "F1"]
    c_rows = []
    d_headers = ["Split", "Detailed Behavior (n)", "B1 Acc/Mal%", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]
    d_rows = []

    for sp in splits:
        rep, preds = load_split_report_and_preds(41, sp)
        y = np.array([int(r["y_int"]) for r in preds], dtype=np.int64)
        for sname in sys_list:
            p = np.array([int(r["preds"][sname]) for r in preds], dtype=np.int64)
            for ci, cname in enumerate(CLASSES3):
                m_true = y == ci
                m_pred = p == ci
                tp = int((m_true & m_pred).sum())
                tn_b = int((m_true & (p == 0)).sum())
                tn_i = int((m_true & (p == 1)).sum())
                tn_m = int((m_true & (p == 2)).sum())
                n_t = int(m_true.sum())
                n_p = int(m_pred.sum())
                prec = tp / n_p if n_p else 0.0
                rec = tp / n_t if n_t else 0.0
                f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
                c_rows.append([sp, SYSTEM_DISPLAY[sname], f"{cname} ({n_t})", tn_b, tn_i, tn_m, 0, f"{prec:.4f}", f"{rec:.4f}", f"{f1:.4f}"])

        # Detailed 6-label breakdown
        by_det = {}
        for r in preds:
            by_det.setdefault(r["detailed_label"], []).append(r)
        for det in sorted(by_det.keys()):
            sub = by_det[det]
            n_sub = len(sub)
            true_c = int(sub[0]["y_int"])
            row = [sp, f"{det} ({n_sub})"]
            for sname in sys_list:
                cnt = Counter(int(r["preds"][sname]) for r in sub)
                cor = cnt[true_c]
                row.append(f"ok {cor}/{n_sub} ({100*cor/n_sub:.1f}%) | {cnt[0]}B/{cnt[1]}I/{cnt[2]}M")
            d_rows.append(row)

    write_csv(tables_dir / "table3a_confusion_matrices_seed41.csv", c_headers, c_rows)
    write_md_table(
        tables_dir / "table3a_confusion_matrices_seed41.md",
        "Table 3a: 3x3+Failure Confusion Matrices & Per-Class Precision/Recall/F1 (Seed 41)",
        "Exact three-truth-row by three-prediction-column (+ failure) confusion tables across `relay_test`, `hard_stress_test`, and `case_heldout_test` (`0` failures everywhere).",
        c_headers,
        c_rows,
    )
    write_csv(tables_dir / "table3b_detailed_behavior_breakdown.csv", d_headers, d_rows)
    write_md_table(
        tables_dir / "table3b_detailed_behavior_breakdown.md",
        "Table 3b: Error Analysis by 6 Detailed Ground-Truth Behaviors (Seed 41)",
        "Counts show correct matches for the 3-way target class followed by the exact `Benign / Insufficient / Malicious` prediction split (`B/I/M`) on each of the six generator behaviors.",
        d_headers,
        d_rows,
    )


def build_table4_e2_masking(tables_dir: Path) -> dict:
    e2 = load_json(TEST_ROOT / "seed_41/eval_e2_masking_relay_test/report_e2_masking_relay_test.json")
    headers = [
        "Mask Level",
        "Method",
        "Macro-F1 (95% relay CI)",
        "Benign FA (n/691)",
        "Attack Recall (n/445)",
        "Uncertain Accused (n/234)",
        "Abstention / Insuff (n/1,370)",
        "Wrongful Ledger Loss (Benign Rep)",
        "dF1 vs MA_R1 (95% CI, McNemar p)",
    ]
    rows = []
    sys_order = ["B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]
    for mk in ("mask_0pct", "mask_25pct", "mask_50pct"):
        blk = e2["by_mask_level"][mk]
        paired = blk.get("paired_vs_T41_MA_R1", {})
        for sname in sys_order:
            m = blk["systems"][sname]
            if sname == "T41_MA_R1":
                ps = "Reference"
            else:
                pk = f"T41_MA_R1_vs_{sname}"
                pr = paired.get(pk)
                if pr:
                    ps = f"MA-sys {pr['relay_bootstrap']['f1_diff']:+.4f} {fmt_ci(pr['relay_bootstrap']['f1_ci95'])}, p={pr['mcnemar']['p_raw']:.4f}"
                else:
                    ps = "-"
            rows.append([
                mk.replace("mask_", "").replace("pct", "%"),
                SYSTEM_DISPLAY[sname],
                f"{m['macro_f1']:.4f} {fmt_ci(m['macro_f1_relay_boot_ci95'])}",
                m["benign_fa"],
                m["malicious_detected"],
                m["uncertain_accused"],
                m["insufficient_outputs"],
                f"{m['wrongful_ledger_loss_benign']:.1f} rep",
                ps,
            ])
    write_csv(tables_dir / "table4_e2_masking.csv", headers, rows)
    write_md_table(
        tables_dir / "table4_e2_masking.md",
        "Table 4: E2 Paired Evidence Masking (`relay_test`, Seed 41, 12 Causal Units)",
        "Identical seeded evidence masks (`0%`, `25%`, `50%`) applied across all five methods using frozen validation thresholds.",
        headers,
        rows,
        notes="Key pattern: At 25% masking, `T41_MA_R1` (`0.8726`) still outperforms both Random Forests (`0.8399`, `0.8469`) with the lowest FA (`3.62%`). At 50% masking, `B2`/`B3` keep abstention nearly flat (~14%) and surge to `10.3%-13.9%` benign FA, whereas `T41_MA_R1` doubles abstention (`15.7% -> 29.7%`) and holds learned-model FA lowest (`8.39%`, `58/691`) at lower recall (`70.1%`).",
    )
    return e2


def build_table5_e3_e4_e5(tables_dir: Path) -> None:
    # E3 Role Removal across all 4 test splits (seed 41) + 3-seed relay_test mean
    e3_headers = ["Split", "Full MA_R1 F1", "Drop Link (dF1)", "Drop Congestion (dF1)", "Drop Mobility (dF1)", "Drop Witness (dF1)", "Interpretation"]
    e3_rows = []
    for sp, interp in [
        ("relay_test", "All 4 roles positive (3-seed mean: L -0.011, C -0.129, M -0.020, W -0.013)"),
        ("easy_test", "All 4 roles positive under clean conditions"),
        ("hard_stress_test", "OOD shift: dropping L/M/W raises F1 (isolated-role miscalibration)"),
        ("case_heldout_test", "Severe OOD shift: dropping Link raises F1 by +0.0417"),
    ]:
        rep, _ = load_split_report_and_preds(41, sp)
        ma = rep["systems"]["T41_MA_R1"]["headline"]["macro_f1"]
        vals = []
        for r in ("link", "congestion", "mobility", "witness"):
            rf1 = rep["systems"][f"E3_drop_{r}"]["headline"]["macro_f1"]
            vals.append(f"{rf1:.4f} ({rf1 - ma:+.4f})")
        e3_rows.append([sp, f"{ma:.4f}", *vals, interp])
    write_csv(tables_dir / "table5a_e3_role_removal.csv", e3_headers, e3_rows)
    write_md_table(
        tables_dir / "table5a_e3_role_removal.md",
        "Table 5a: E3 Individual Specialist Removal Ablation (Seed 41 Across All 4 Sealed Test Splits)",
        "Each row removes one specialist from the calibrated arbiter (using a 3-specialist arbiter fitted identically on `Cal_R` with locked validation thresholds).",
        e3_headers,
        e3_rows,
    )

    # E4 Exact 1e-6 Provenance Citations across all 6 test runs (30 models x 60 cases = 1,800)
    e4_headers = ["Split & Seed", "Link", "Congestion", "Mobility", "Witness", "Single-Agent (B3)", "Total Verified (1e-6)", "Token-0 Match"]
    e4_rows = []
    grand_ok, grand_n = 0, 0
    for sd, sp in [(41, "relay_test"), (42, "relay_test"), (43, "relay_test"), (41, "easy_test"), (41, "hard_stress_test"), (41, "case_heldout_test")]:
        rep, _ = load_split_report_and_preds(sd, sp)
        e4 = rep["e4_exact_1e6_provenance_citations"]
        cells = []
        tot_ok, tot_n, tok0_ok = 0, 0, 0
        for task in ("link", "congestion", "mobility", "witness", "single_agent"):
            v = e4[task]
            ok = int(v["all_citations_verified_count"])
            n = int(v["sampled"])
            tr = int(v["truncated"])
            tot_ok += ok
            tot_n += n
            tok0_ok += int(str(v["token0_greedy_matches_forward_argmax"]).split("/")[0])
            cells.append(f"{ok}/{n}" + (f" (trunc={tr})" if tr else ""))
        grand_ok += tot_ok
        grand_n += tot_n
        e4_rows.append([f"{sp} (s{sd})", *cells, f"{tot_ok}/{tot_n} ({100*tot_ok/tot_n:.2f}%)", f"{tok0_ok}/{tot_n}"])
    e4_rows.append(["**Grand Total (30 model runs)**", "-", "-", "-", "-", "-", f"**{grand_ok}/{grand_n} ({100*grand_ok/grand_n:.2f}%)**", "-"])
    write_csv(tables_dir / "table5b_e4_provenance_citations.csv", e4_headers, e4_rows)
    write_md_table(
        tables_dir / "table5b_e4_provenance_citations.md",
        "Table 5b: E4 Exact 1e-6 Provenance Citation Verification Across All Sealed Test Splits",
        "60 label-free shuffled windows per model (`max_new_tokens=300`, tolerance `1e-6`). Truncated or unparseable outputs count as failures. Note: verifies exact provenance copying from `CITABLE_EXACT`, not causal reasoning.",
        e4_headers,
        e4_rows,
    )

    # E5 Arbiter Ablation (relay_test, all 3 seeds + mean)
    vv = load_json(TEST_ROOT / "final_verdicts/t41_final_verdicts_e5_e8.json")["e5_arbiter_ablation_relay_test"]
    e5_headers = ["Arbiter Variant", "Seed 41 F1 (FA / Rec)", "Seed 42 F1 (FA / Rec)", "Seed 43 F1 (FA / Rec)", "3-Seed Mean F1 +/- SD", "Delta vs Learned"]
    arb_keys = [
        ("T41_MA_R1_learned_arbiter", "Learned Cal_R Logistic Arbiter (T41_MA_R1)"),
        ("E5_equal_mean_prob_far_cal", "Equal-Weight 4-Role Mean Prob (val t_mal)"),
        ("E5_equal_mean_prob_argmax", "Equal-Weight 4-Role Mean Prob (argmax)"),
        ("E5_majority_vote", "Discrete 4-Role Majority Vote (ties->Insuff)"),
        ("E5_asymmetric_veto", "Unlearned Proposal-Style Asymmetric Veto"),
    ]
    e5_rows = []
    ma_mean = statistics.mean(vv[f"seed_{sd}"]["methods"]["T41_MA_R1_learned_arbiter"]["macro_f1"] for sd in (41, 42, 43))
    for ak, label in arb_keys:
        cells = []
        f1s = []
        for sd in (41, 42, 43):
            m = vv[f"seed_{sd}"]["methods"][ak]
            f1s.append(m["macro_f1"])
            cells.append(f"{m['macro_f1']:.4f} ({100*m['far_value']:.2f}% / {100*m['mal_rec_value']:.1f}%)")
        mn = statistics.mean(f1s)
        sdv = statistics.pstdev(f1s)
        e5_rows.append([label, *cells, f"{mn:.4f} +/- {sdv:.4f}", f"{mn - ma_mean:+.4f}" if ak != "T41_MA_R1_learned_arbiter" else "Reference"])
    write_csv(tables_dir / "table5c_e5_arbiter_ablation.csv", e5_headers, e5_rows)
    write_md_table(
        tables_dir / "table5c_e5_arbiter_ablation.md",
        "Table 5c: E5 Arbiter Ablation (`relay_test`, All 3 Frozen Seeds)",
        "All variants consume the exact same four isolated specialists' probability outputs on `relay_test` (1,370 windows).",
        e5_headers,
        e5_rows,
    )


def build_table6_e8_scenarios(tables_dir: Path) -> None:
    e8 = load_json(TEST_ROOT / "final_verdicts/t41_final_verdicts_e5_e8.json")["e8_scenario_breakdown_seed41"]
    headers = [
        "Split",
        "Scenario (n | B/M)",
        "B1 (F1 | FA | Rec)",
        "B2 Plain RF (F1 | FA | Rec)",
        "B2 Strong RF (F1 | FA | Rec)",
        "B3 Single-Agent (F1 | FA | Rec)",
        "MA_R1 Multi-Agent (F1 | FA | Rec)",
    ]
    rows = []
    for sp in ("relay_test", "easy_test", "hard_stress_test", "case_heldout_test"):
        for tg, d in e8[sp].items():
            s = d["systems"]
            row = [sp, f"{tg} ({d['n_windows']} | {d['benign_n']}B/{d['malicious_n']}M)"]
            for sname in ("B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"):
                st = s[sname]
                fa_short = st["benign_fa"].split("(")[-1].rstrip(")") if "(" in st["benign_fa"] else "n/a"
                rec_short = st["mal_rec"].split("(")[-1].rstrip(")") if "(" in st["mal_rec"] else "n/a"
                row.append(f"{st['macro_f1']:.3f} | {fa_short} | {rec_short}")
            rows.append(row)
    write_csv(tables_dir / "table6_e8_scenarios_s1_s6.csv", headers, rows)
    write_md_table(
        tables_dir / "table6_e8_scenarios_s1_s6.md",
        "Table 6: E8 Scenario Breakdown (`S1-S6`, Fixed `relay_train` Thresholds, Seed 41)",
        "Scenarios defined strictly from `relay_train` percentiles (`configs/scenarios_s1_s6.json`). Note: `S6` strata contain malicious windows only (`benign_n = 0`), so `Rec` (attack recall) is the primary metric on `S6` while 3-class `macro_f1` is capped at `1/3`.",
        headers,
        rows,
    )


def build_table7_cost_and_matched_recall(tables_dir: Path) -> None:
    rep41, _ = load_split_report_and_preds(41, "relay_test")
    c = rep41["cost_accounting"]
    headers = ["Method", "Calls/Win", "Median Prompt Tokens/Win", "GPU Forward Time/Win (2x H100 NVL)", "Pure Train GPU-h (1 seed)", "Train+Cal GPU-h (1 seed)", "Hardware / Notes"]
    rows = [
        ["B1 Threshold Watchdog", "0 (rule)", "0", "<0.0001 s (CPU)", "0", "0", "CPU deterministic rule"],
        ["B2 Plain RF (43 feats, 1 seed)", "0 (tree)", "0", "<0.0005 s (CPU)", "0 (~2 s CPU)", "0", "scikit-learn RF on CPU"],
        ["B2 Strong RF (220 feats, 20-seed)", "0 (tree)", "0", "~0.008 s (CPU)", "0 (~35 s CPU)", "0", "4,000 trees (20 seeds x 200)"],
        [
            "B3 Single-Agent (Qwen3.5-9B LoRA)",
            f"{c['T41_B3_recalibrated']['calls_per_window']:.1f}",
            f"{c['T41_B3_recalibrated']['median_prompt_tokens_per_window']}",
            f"{c['T41_B3_recalibrated']['forward_gpu_seconds_per_window']:.3f} s",
            f"{c['T41_B3_recalibrated']['pure_train_gpu_hours']:.2f}",
            f"{c['T41_B3_recalibrated']['total_train_plus_cal_gpu_hours']:.2f}",
            "bf16 LoRA, 1 full-context call/win",
        ],
        [
            "MA_R1 Multi-Agent (4x Qwen3.5-9B LoRA)",
            f"{c['T41_MA_R1']['calls_per_window']:.1f}",
            f"{c['T41_MA_R1']['median_prompt_tokens_per_window']}",
            f"{c['T41_MA_R1']['forward_gpu_seconds_per_window']:.3f} s",
            f"{c['T41_MA_R1']['pure_train_gpu_hours']:.2f}",
            f"{c['T41_MA_R1']['total_train_plus_cal_gpu_hours']:.2f}",
            "bf16 LoRA, 4 role-isolated calls + Cal_R logistic arbiter",
        ],
    ]
    write_csv(tables_dir / "table7a_compute_cost.csv", headers, rows)
    write_md_table(
        tables_dir / "table7a_compute_cost.md",
        "Table 7a: Per-Window Runtime, Token, Call, and Training Compute Accounting",
        "Measured on `relay_test` (1,370 windows, seed 41) using 2x NVIDIA H100 NVL (96 GB). Full sealed test suite (`Slurm Job 1036`, 6,110 test windows + 1,800 E4 generations + E2 25%/50% masking) completed in `02:08:36` wall time (`4.29` GPU-hours).",
        headers,
        rows,
    )

    # Table 7b: Matched-recall FA difference bootstrap on relay_test (seed 41)
    mr = rep41["fa_diff_bootstrap_at_matched_recall"]
    m_headers = ["Comparison (A - B)", "Recall >= 88%", "Recall >= 90%", "Recall >= 91%", "Recall >= 92%"]
    m_rows = []
    for k in (
        "T41_MA_R1_minus_B2_RF_142",
        "T41_MA_R1_minus_B2_RF_strong_142",
        "T41_MA_R1_minus_T41_B3_recalibrated",
        "T41_B3_recalibrated_minus_B2_RF_strong_142",
    ):
        row = [k]
        for rk in ("rec>=88%", "rec>=90%", "rec>=91%", "rec>=92%"):
            d = mr[k][rk]
            row.append(f"{100*d['far_diff_a_minus_b']:+.2f}pp [{100*d['ci95'][0]:+.2f}, {100*d['ci95'][1]:+.2f}] (p_lower={d['p_boot_a_lower_fa']:.2f})")
        m_rows.append(row)
    write_csv(tables_dir / "table7b_matched_recall_fa_relay_test.csv", m_headers, m_rows)
    write_md_table(
        tables_dir / "table7b_matched_recall_fa_relay_test.md",
        "Table 7b: Matched-Recall Benign False-Accusation Differences (`relay_test`, Seed 41)",
        "Relay-clustered bootstrap (`2,000` resamples over 38 unseen relays) re-selecting thresholds inside each resample to match target malicious recall. Negative values favor Method A (lower FA).",
        m_headers,
        m_rows,
    )


def generate_figures(figs_dir: Path, e2_data: dict) -> None:
    figs_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "legend.fontsize": 8.5,
        "figure.dpi": 150,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })

    # --- FIGURE 1: Split Regime Comparison (Macro-F1 & Benign FA across all 4 sealed test splits) ---
    splits = ["relay_test", "easy_test", "hard_stress_test", "case_heldout_test"]
    split_labels = ["relay_test\n(n=1,370)", "easy_test\n(n=500)", "hard_stress\n(n=1,000)", "case_heldout\n(n=500)"]
    methods = ["B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]
    reps = {sp: load_split_report_and_preds(41, sp)[0] for sp in splits}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.6))
    x = np.arange(len(splits))
    w = 0.19
    for i, m in enumerate(methods):
        f1s, f1_lo, f1_hi = [], [], []
        fas, fa_lo, fa_hi = [], [], []
        for sp in splits:
            h = reps[sp]["systems"][m]["headline"]
            f1 = h["macro_f1"]
            ci = h["macro_f1_relay_boot_ci95"]
            f1s.append(f1)
            f1_lo.append(max(0, f1 - ci[0]))
            f1_hi.append(max(0, ci[1] - f1))
            fa = 100.0 * h["far_value"]
            wci = h["far_wilson_ci95"]
            fas.append(fa)
            fa_lo.append(max(0, fa - 100.0 * wci[0]))
            fa_hi.append(max(0, 100.0 * wci[1] - fa))
        offs = x + (i - 1.5) * w
        ax1.bar(offs, f1s, width=w, label=SYSTEM_DISPLAY[m], color=COLORS[m], edgecolor="white", linewidth=0.6)
        ax1.errorbar(offs, f1s, yerr=[f1_lo, f1_hi], fmt="none", ecolor="#222222", elinewidth=1.0, capsize=2.5)
        ax2.bar(offs, fas, width=w, label=SYSTEM_DISPLAY[m], color=COLORS[m], edgecolor="white", linewidth=0.6)
        ax2.errorbar(offs, fas, yerr=[fa_lo, fa_hi], fmt="none", ecolor="#222222", elinewidth=1.0, capsize=2.5)

    ax1.set_xticks(x)
    ax1.set_xticklabels(split_labels)
    ax1.set_ylim(0.55, 1.0)
    ax1.set_ylabel("3-Class Macro-F1 (95% relay-clustered CI)")
    ax1.set_title("(a) Macro-F1: In-Distribution vs. OOD Stress Splits")
    ax1.axvline(1.5, color="#888888", linestyle="--", linewidth=0.9)
    ax1.text(0.5, 0.975, "In-Dist / Clean", ha="center", fontsize=8.5, color="#444444")
    ax1.text(2.5, 0.975, "OOD Stress / Shift", ha="center", fontsize=8.5, color="#444444")
    ax1.grid(axis="y", alpha=0.25)

    ax2.set_xticks(x)
    ax2.set_xticklabels(split_labels)
    ax2.set_ylim(0, 26)
    ax2.set_ylabel("Benign False-Accusation Rate % (95% Wilson CI)")
    ax2.set_title("(b) Benign False Accusations (Lower is Safer)")
    ax2.axhline(5.0, color="#d62728", linestyle=":", linewidth=1.2, label="5% Val FAR Cap")
    ax2.axvline(1.5, color="#888888", linestyle="--", linewidth=0.9)
    ax2.grid(axis="y", alpha=0.25)
    ax2.legend(loc="upper left", frameon=True, framealpha=0.9)

    fig.suptitle("Sealed Test Evaluation Across All 4 Partitions (Fixed Primary Seed 41, Freeze c6fc435)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(figs_dir / "fig1_split_regime_comparison.png", dpi=300, bbox_inches="tight")
    fig.savefig(figs_dir / "fig1_split_regime_comparison.pdf", bbox_inches="tight")
    plt.close(fig)

    # --- FIGURE 2: E2 Paired Evidence Masking (0% -> 25% -> 50%) ---
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.1))
    xs = [0, 25, 50]
    mkeys = ["mask_0pct", "mask_25pct", "mask_50pct"]
    for m in ["B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]:
        f1s = [e2_data["by_mask_level"][mk]["systems"][m]["macro_f1"] for mk in mkeys]
        fas = [100.0 * e2_data["by_mask_level"][mk]["systems"][m]["far_value"] for mk in mkeys]
        ins = [100.0 * int(e2_data["by_mask_level"][mk]["systems"][m]["insufficient_outputs"].split("/")[0]) / 1370.0 for mk in mkeys]
        lw = 2.6 if m == "T41_MA_R1" else 1.8
        mk_sym = "o" if m == "T41_MA_R1" else "s"
        axes[0].plot(xs, f1s, marker=mk_sym, linewidth=lw, label=SYSTEM_DISPLAY[m], color=COLORS[m])
        axes[1].plot(xs, fas, marker=mk_sym, linewidth=lw, label=SYSTEM_DISPLAY[m], color=COLORS[m])
        axes[2].plot(xs, ins, marker=mk_sym, linewidth=lw, label=SYSTEM_DISPLAY[m], color=COLORS[m])

    axes[0].set_title("(a) 3-Class Macro-F1")
    axes[0].set_ylabel("Macro-F1")
    axes[0].set_ylim(0.60, 0.98)
    axes[1].set_title("(b) Benign False Accusations (%)")
    axes[1].set_ylabel("Benign FA (%)")
    axes[1].axhline(5.0, color="#d62728", linestyle=":", linewidth=1.1, label="5% Val FAR Cap")
    axes[1].set_ylim(0, 16)
    axes[2].set_title("(c) Abstention Rate (Insufficient Evidence %)")
    axes[2].set_ylabel("Insufficient Outputs (%)")
    axes[2].set_ylim(10, 34)
    for ax in axes:
        ax.set_xticks(xs)
        ax.set_xticklabels(["0%", "25%", "50%"])
        ax.set_xlabel("Paired Masked Causal Units")
        ax.grid(alpha=0.25)
    axes[1].legend(loc="upper left", frameon=True, framealpha=0.92)
    fig.suptitle("E2 Paired Evidence Masking on Sealed relay_test (Seed 41, n=1,370)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(figs_dir / "fig2_e2_masking_tradeoff.png", dpi=300, bbox_inches="tight")
    fig.savefig(figs_dir / "fig2_e2_masking_tradeoff.pdf", bbox_inches="tight")
    plt.close(fig)

    # --- FIGURE 3: E3 Role Removal (ID vs OOD) & E5 Arbiter Ablation ---
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.5))
    roles = ["link", "congestion", "mobility", "witness"]
    r_labels = ["-Link", "-Congestion", "-Mobility", "-Witness"]
    sp_colors = {"relay_test": "#2ca02c", "easy_test": "#74c476", "hard_stress_test": "#e6550d", "case_heldout_test": "#a63603"}
    rx = np.arange(len(roles))
    rw = 0.19
    for i, sp in enumerate(splits):
        ma = reps[sp]["systems"]["T41_MA_R1"]["headline"]["macro_f1"]
        deltas = [reps[sp]["systems"][f"E3_drop_{r}"]["headline"]["macro_f1"] - ma for r in roles]
        ax1.bar(rx + (i - 1.5) * rw, deltas, width=rw, label=sp, color=sp_colors[sp], edgecolor="white")
    ax1.axhline(0.0, color="#222222", linewidth=1.0)
    ax1.set_xticks(rx)
    ax1.set_xticklabels(r_labels)
    ax1.set_ylabel("Delta Macro-F1 (Drop Role minus Full MA_R1)")
    ax1.set_title("(a) E3 Role Removal: Helps In-Dist, Hurts Under OOD Shift")
    ax1.legend(loc="lower right", frameon=True, framealpha=0.9)
    ax1.grid(axis="y", alpha=0.25)

    vv_e5 = load_json(TEST_ROOT / "final_verdicts/t41_final_verdicts_e5_e8.json")["e5_arbiter_ablation_relay_test"]
    e5_keys = ["T41_MA_R1_learned_arbiter", "E5_equal_mean_prob_far_cal", "E5_majority_vote", "E5_asymmetric_veto"]
    e5_lbls = ["Learned\nArbiter\n(MA_R1)", "Equal-Mean\nProb\n(val t_mal)", "Discrete\nMajority\nVote", "Unlearned\nAsymmetric\nVeto"]
    e5_means, e5_stds = [], []
    for ak in e5_keys:
        vals = [vv_e5[f"seed_{sd}"]["methods"][ak]["macro_f1"] for sd in (41, 42, 43)]
        e5_means.append(statistics.mean(vals))
        e5_stds.append(statistics.pstdev(vals))
    ex = np.arange(len(e5_keys))
    bars = ax2.bar(ex, e5_means, yerr=e5_stds, capsize=4, color=["#2ca02c", "#59a14f", "#edc948", "#e15759"], edgecolor="white")
    for b, mn in zip(bars, e5_means):
        ax2.text(b.get_x() + b.get_width() / 2, mn + 0.012, f"{mn:.3f}", ha="center", va="bottom", fontsize=9, fontweight="bold")
    ax2.set_xticks(ex)
    ax2.set_xticklabels(e5_lbls)
    ax2.set_ylim(0.55, 1.02)
    ax2.set_ylabel("3-Seed Mean Macro-F1 (+/- SD) on relay_test")
    ax2.set_title("(b) E5 Arbiter Ablation (Same 4 Specialists)")
    ax2.grid(axis="y", alpha=0.25)

    fig.suptitle("Diagnostic Ablations: Specialist Role Contributions (E3) and Arbitration Design (E5)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(figs_dir / "fig3_e3_role_and_e5_arbiter_ablations.png", dpi=300, bbox_inches="tight")
    fig.savefig(figs_dir / "fig3_e3_role_and_e5_arbiter_ablations.pdf", bbox_inches="tight")
    plt.close(fig)

    # --- FIGURE 4: E8 Scenario FA on case_heldout_test & MockLedger Wrongful Payment Withheld ---
    e8 = load_json(TEST_ROOT / "final_verdicts/t41_final_verdicts_e5_e8.json")["e8_scenario_breakdown_seed41"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.5))
    scens = ["S1_normal_urban", "S2_congested_intersection", "S3_high_speed_highway", "S4_obstructed_channel", "S5_sparse_monitoring"]
    sc_lbls = ["S1\nNormal", "S2\nCongested", "S3\nHighway", "S4\nObstructed", "S5\nSparse"]
    sx = np.arange(len(scens))
    sw = 0.25
    for i, m in enumerate(["B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]):
        vals = []
        for sc in scens:
            fa_s = e8["case_heldout_test"][sc]["systems"][m]["benign_fa"]
            vals.append(float(fa_s.split("(")[1].split("%")[0]))
        ax1.bar(sx + (i - 1) * sw, vals, width=sw, label=SYSTEM_DISPLAY[m], color=COLORS[m], edgecolor="white")
    ax1.set_xticks(sx)
    ax1.set_xticklabels(sc_lbls)
    ax1.set_ylabel("Benign False-Accusation Rate (%)")
    ax1.set_title("(a) E8 Scenarios S1-S5 Benign FA on case_heldout_test")
    ax1.legend(loc="upper left", frameon=True, framealpha=0.9)
    ax1.grid(axis="y", alpha=0.25)

    # Right panel: MockLedger Wrongful Reputation Lost across the 4 test splits
    lx = np.arange(len(splits))
    lw_b = 0.16
    for i, m in enumerate(["B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"]):
        vals = []
        for sp in splits:
            _, preds = load_split_report_and_preds(41, sp)
            vals.append(compute_exact_mock_ledger_loss(preds, m)["reputation_lost"])
        ax2.bar(lx + (i - 2) * lw_b, vals, width=lw_b, label=SYSTEM_DISPLAY[m], color=COLORS[m], edgecolor="white")
    ax2.set_xticks(lx)
    ax2.set_xticklabels(split_labels)
    ax2.set_ylabel("Wrongful Reputation Lost (MockLedger rep units)")
    ax2.set_title("(b) Honest-Relay Wrongful Reputation Loss (Lower is Safer)")
    ax2.legend(loc="upper left", frameon=True, framealpha=0.9)
    ax2.grid(axis="y", alpha=0.25)

    fig.suptitle("Scenario Safety Breakdown (E8) and Simulated Ledger Impact (Seed 41)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(figs_dir / "fig4_e8_scenarios_and_ledger.png", dpi=300, bbox_inches="tight")
    fig.savefig(figs_dir / "fig4_e8_scenarios_and_ledger.pdf", bbox_inches="tight")
    plt.close(fig)

    # --- FIGURE 5 (optional when local probs + fitted_models present): FAR vs Attack Recall Curve on relay_test ---
    if (LOCAL_S41 / "fitted_models/T41_MA_R1_arbiter.joblib").exists() and (LOCAL_S41 / "eval_relay_test/infer/link/probs.jsonl").exists():
        import joblib
        from iov_diagnosis.random_forest import extract_features
        from scripts.strong_rf_control import extract_full_parity_220_features
        from scripts.t41_eval_split import apply_far_threshold_int, load_jsonl_map, stack_prob_logprob

        cases = [c for c in iter_cases(DEFAULT_ARCHIVE, "relay_test") if c.status != "invalid_input"]
        cids = [c.case_id for c in cases]
        _, preds41 = load_split_report_and_preds(41, "relay_test")
        y = np.array([int(r["y_int"]) for r in preds41], dtype=np.int64)
        ben, mal = (y == 0), (y == 2)

        infer_probs = {t: load_jsonl_map(LOCAL_S41 / f"eval_relay_test/infer/{t}/probs.jsonl") for t in (*ROLES, "single_agent")}

        arb_ma = joblib.load(LOCAL_S41 / "fitted_models/T41_MA_R1_arbiter.joblib")
        p3_ma = arb_ma.predict_proba(stack_prob_logprob(infer_probs, cids, ROLES))

        arb_b3 = joblib.load(LOCAL_S41 / "fitted_models/T41_B3_recalibrator.joblib")
        p3_b3 = arb_b3.predict_proba(stack_prob_logprob(infer_probs, cids, ("single_agent",)))

        rf_plain = joblib.load(LOCAL_S41 / "fitted_models/B2_RF_142.joblib")
        order_rf = [list(rf_plain.classes_).index(c) for c in CLASSES3]
        p3_rf = rf_plain.predict_proba(np.vstack([extract_features(c) for c in cases]))[:, order_rf]

        rf_strong = joblib.load(LOCAL_S41 / "fitted_models/B2_RF_strong_142.joblib")
        p3_rfs = rf_strong.predict_proba(np.vstack([extract_full_parity_220_features(c) for c in cases]))

        thr_lock = load_json(ROOT / "artifacts/freeze/freeze_seed_41.json")["fixed_thresholds"]["systems"]

        fig, ax = plt.subplots(figsize=(7.6, 4.9))
        grid = np.linspace(0.05, 0.95, 181)
        for sname, p3 in [
            ("B2_RF_142", p3_rf),
            ("B2_RF_strong_142", p3_rfs),
            ("T41_B3_recalibrated", p3_b3),
            ("T41_MA_R1", p3_ma),
        ]:
            xs_fa, ys_rec = [], []
            for t in grid:
                pr = apply_far_threshold_int(p3, float(t))
                xs_fa.append(100.0 * float(((pr == 2) & ben).sum()) / float(ben.sum()))
                ys_rec.append(100.0 * float(((pr == 2) & mal).sum()) / float(mal.sum()))
            ax.plot(xs_fa, ys_rec, linewidth=2.3 if sname == "T41_MA_R1" else 1.7, color=COLORS[sname], label=SYSTEM_DISPLAY[sname])
            # Pinned locked validation threshold marker (exact reproduction check against frozen headline predictions!)
            t_val = float(thr_lock[sname]["t_mal"])
            pr_l = apply_far_threshold_int(p3, t_val)
            hl_pr = np.array([int(r["preds"][sname]) for r in preds41], dtype=np.int64)
            assert np.array_equal(pr_l, hl_pr), f"Fig 5 reproduction mismatch for {sname}"
            fa_l = 100.0 * float(((pr_l == 2) & ben).sum()) / float(ben.sum())
            rec_l = 100.0 * float(((pr_l == 2) & mal).sum()) / float(mal.sum())
            ax.scatter([fa_l], [rec_l], s=80, color=COLORS[sname], edgecolor="black", linewidth=1.2, zorder=6)

        ax.axvline(5.0, color="#d62728", linestyle=":", linewidth=1.3, label="5% Val FAR Cap")
        ax.scatter([], [], s=65, color="white", edgecolor="black", linewidth=1.1, label="Locked Val Threshold (freeze c6fc435)")
        ax.set_xlim(0.0, 6.5)
        ax.set_ylim(85.0, 99.0)
        ax.set_xlabel("Benign False-Accusation Rate (%) on relay_test")
        ax.set_ylabel("Malicious Attack Recall (%) on relay_test")
        ax.set_title("Operating-Point Trade-Off on Sealed relay_test (Seed 41, n=1,370)")
        ax.grid(alpha=0.25)
        ax.legend(loc="lower right", frameon=True, framealpha=0.93)
        fig.tight_layout()
        fig.savefig(figs_dir / "fig5_far_recall_operating_curves.png", dpi=300, bbox_inches="tight")
        fig.savefig(figs_dir / "fig5_far_recall_operating_curves.pdf", bbox_inches="tight")
        plt.close(fig)


def select_deterministic_worked_traces(out_dir: Path) -> dict:
    """Strictly execute pre-registered configs/demo_case_rules.json (commit 2585cde) on relay_test seed 41."""
    rules_cfg = load_json(DEMO_RULES_PATH)
    rep41, preds41 = load_split_report_and_preds(41, "relay_test")
    cases_by_id = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, "relay_test") if c.status != "invalid_input"}

    # Load E4 60-case generated citation checks for all 5 models on seed 41 relay_test
    gen_by_task = {}
    for task in (*ROLES, "single_agent"):
        rows = load_jsonl(TEST_ROOT / f"seed_41/eval_relay_test/infer/{task}/gen_check.jsonl")
        gen_by_task[task] = {r["case_id"]: r for r in rows}
    e4_cids = set(gen_by_task["link"].keys())

    # Optional local per-specialist exact probabilities
    probs_by_task = {}
    if (LOCAL_S41 / "eval_relay_test/infer/link/probs.jsonl").exists():
        for task in (*ROLES, "single_agent"):
            probs_by_task[task] = {r["case_id"]: r["probs"] for r in load_jsonl(LOCAL_S41 / f"eval_relay_test/infer/{task}/probs.jsonl")}

    def all4_verified(cid: str) -> bool:
        return cid in e4_cids and all(bool(gen_by_task[r][cid]["all_citations_verified_1e6"]) for r in ROLES)

    def any4_failed(cid: str) -> bool:
        return cid in e4_cids and any(not bool(gen_by_task[r][cid]["all_citations_verified_1e6"]) for r in ROLES)

    # Full-split base-rate counts (mandated by configs/demo_case_rules.json)
    hd_labels = {"honest_link_degradation", "honest_congestion_full_queue"}
    base_rates = {
        "total_relay_test_windows": len(preds41),
        "e4_citation_pass_rate_ma_4roles": {
            r: f"{rep41['e4_exact_1e6_provenance_citations'][r]['all_citations_verified_count']}/{rep41['e4_exact_1e6_provenance_citations'][r]['sampled']}"
            for r in (*ROLES, "single_agent")
        },
        "e4_ma_4roles_total": f"{sum(rep41['e4_exact_1e6_provenance_citations'][r]['all_citations_verified_count'] for r in ROLES)}/240",
        "overall_MA_vs_B2_strong": {
            "MA_right_B2s_wrong": sum(1 for r in preds41 if r["preds"]["T41_MA_R1"] == r["y_int"] and r["preds"]["B2_RF_strong_142"] != r["y_int"]),
            "B2s_right_MA_wrong": sum(1 for r in preds41 if r["preds"]["B2_RF_strong_142"] == r["y_int"] and r["preds"]["T41_MA_R1"] != r["y_int"]),
        },
        "overall_MA_vs_B3": {
            "MA_right_B3_wrong": sum(1 for r in preds41 if r["preds"]["T41_MA_R1"] == r["y_int"] and r["preds"]["T41_B3_recalibrated"] != r["y_int"]),
            "B3_right_MA_wrong": sum(1 for r in preds41 if r["preds"]["T41_B3_recalibrated"] == r["y_int"] and r["preds"]["T41_MA_R1"] != r["y_int"]),
        },
        "honest_degradation_MA_benign_vs_strong_or_B3_err": sum(
            1 for r in preds41 if r["detailed_label"] in hd_labels and r["preds"]["T41_MA_R1"] == 0 and (r["preds"]["B2_RF_strong_142"] != 0 or r["preds"]["T41_B3_recalibrated"] != 0)
        ),
        "honest_degradation_MA_err_vs_strong_or_B3_benign": sum(
            1 for r in preds41 if r["detailed_label"] in hd_labels and r["preds"]["T41_MA_R1"] != 0 and (r["preds"]["B2_RF_strong_142"] == 0 or r["preds"]["T41_B3_recalibrated"] == 0)
        ),
        "selective_fwd_MA_mal_vs_strong_or_B3_miss": sum(
            1 for r in preds41 if r["detailed_label"] == "malicious_selective_forwarding" and r["preds"]["T41_MA_R1"] == 2 and (r["preds"]["B2_RF_strong_142"] != 2 or r["preds"]["T41_B3_recalibrated"] != 2)
        ),
        "selective_fwd_MA_miss_vs_strong_or_B3_mal": sum(
            1 for r in preds41 if r["detailed_label"] == "malicious_selective_forwarding" and r["preds"]["T41_MA_R1"] != 2 and (r["preds"]["B2_RF_strong_142"] == 2 or r["preds"]["T41_B3_recalibrated"] == 2)
        ),
        "uncertain_MA_insuff_vs_strong_or_B3_mal": sum(
            1 for r in preds41 if r["detailed_label"] == "uncertain_needs_more_evidence" and r["preds"]["T41_MA_R1"] == 1 and (r["preds"]["B2_RF_strong_142"] == 2 or r["preds"]["T41_B3_recalibrated"] == 2)
        ),
        "uncertain_MA_mal_vs_strong_or_B3_not_mal": sum(
            1 for r in preds41 if r["detailed_label"] == "uncertain_needs_more_evidence" and r["preds"]["T41_MA_R1"] == 2 and (r["preds"]["B2_RF_strong_142"] != 2 or r["preds"]["T41_B3_recalibrated"] != 2)
        ),
    }

    def first_match(tiers):
        for tier_name, pool_name, pred_fn in tiers:
            for r in preds41:
                if pool_name == "e4_60_sample" and r["case_id"] not in e4_cids:
                    continue
                if pred_fn(r):
                    return r, tier_name, pool_name
        return None, "unmatched", "none"

    selections_raw = {
        "rule_1_benign_exoneration": first_match([
            ("tier_1_primary", "e4_60_sample", lambda r: r["detailed_label"] in hd_labels and r["preds"]["T41_MA_R1"] == 0 and all4_verified(r["case_id"]) and (r["preds"]["B2_RF_strong_142"] != 0 or r["preds"]["T41_B3_recalibrated"] != 0)),
            ("tier_2_fallback_plain_b2", "e4_60_sample", lambda r: r["detailed_label"] in hd_labels and r["preds"]["T41_MA_R1"] == 0 and all4_verified(r["case_id"]) and r["preds"]["B2_RF_142"] != 0),
            ("tier_3_fallback_any_verified_benign", "e4_60_sample", lambda r: r["detailed_label"] in hd_labels and r["preds"]["T41_MA_R1"] == 0 and all4_verified(r["case_id"])),
        ]),
        "rule_2_malicious_selective_forwarding": first_match([
            ("tier_1_primary", "e4_60_sample", lambda r: r["detailed_label"] == "malicious_selective_forwarding" and r["preds"]["T41_MA_R1"] == 2 and all4_verified(r["case_id"]) and (r["preds"]["B2_RF_strong_142"] != 2 or r["preds"]["T41_B3_recalibrated"] != 2)),
            ("tier_2_fallback_plain_b2", "e4_60_sample", lambda r: r["detailed_label"] == "malicious_selective_forwarding" and r["preds"]["T41_MA_R1"] == 2 and all4_verified(r["case_id"]) and r["preds"]["B2_RF_142"] != 2),
            ("tier_3_fallback_any_verified_selective", "e4_60_sample", lambda r: r["detailed_label"] == "malicious_selective_forwarding" and r["preds"]["T41_MA_R1"] == 2 and all4_verified(r["case_id"])),
        ]),
        "rule_3_uncertain_abstention": first_match([
            ("tier_1_primary", "e4_60_sample", lambda r: r["detailed_label"] == "uncertain_needs_more_evidence" and r["preds"]["T41_MA_R1"] == 1 and all4_verified(r["case_id"]) and (r["preds"]["B2_RF_strong_142"] == 2 or r["preds"]["T41_B3_recalibrated"] == 2)),
            ("tier_2_fallback_any_verified_abstention", "e4_60_sample", lambda r: r["detailed_label"] == "uncertain_needs_more_evidence" and r["preds"]["T41_MA_R1"] == 1 and all4_verified(r["case_id"])),
        ]),
        "rule_4_ma_error_comparator_win": first_match([
            ("tier_1_e4_benign_fa_comparator_right", "e4_60_sample", lambda r: r["y_int"] == 0 and r["preds"]["T41_MA_R1"] == 2 and (r["preds"]["B2_RF_strong_142"] == 0 or r["preds"]["T41_B3_recalibrated"] == 0)),
            ("tier_2_e4_missed_malicious_comparator_right", "e4_60_sample", lambda r: r["y_int"] == 2 and r["preds"]["T41_MA_R1"] != 2 and (r["preds"]["B2_RF_strong_142"] == 2 or r["preds"]["T41_B3_recalibrated"] == 2)),
            ("tier_3_e4_any_ma_error_comparator_right", "e4_60_sample", lambda r: r["preds"]["T41_MA_R1"] != r["y_int"] and (r["preds"]["B2_RF_strong_142"] == r["y_int"] or r["preds"]["T41_B3_recalibrated"] == r["y_int"])),
            ("tier_4_full_split_benign_fa_comparator_right", "full_relay_test", lambda r: r["y_int"] == 0 and r["preds"]["T41_MA_R1"] == 2 and (r["preds"]["B2_RF_strong_142"] == 0 or r["preds"]["T41_B3_recalibrated"] == 0)),
            ("tier_5_full_split_any_ma_error_comparator_right", "full_relay_test", lambda r: r["preds"]["T41_MA_R1"] != r["y_int"] and (r["preds"]["B2_RF_strong_142"] == r["y_int"] or r["preds"]["T41_B3_recalibrated"] == r["y_int"])),
            ("tier_6_fallback_any_ma_error", "full_relay_test", lambda r: r["preds"]["T41_MA_R1"] != r["y_int"]),
        ]),
        "rule_5_failure_and_verifier_guard": first_match([
            ("tier_1_real_e4_failure", "e4_60_sample", lambda r: any4_failed(r["case_id"])),
        ]),
    }

    traces_out = {
        "schema": "t17_deterministic_worked_traces_v1",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rules_source": "configs/demo_case_rules.json (locked pre-results in commit 2585cde)",
        "frozen_eval_source": "artifacts/test_frozen/seed_41/eval_relay_test/ (Slurm Job 1036, freeze c6fc435)",
        "paper_primary_three_traces": rules_cfg["paper_t17_worked_traces_mapping"]["primary_three_traces"],
        "paper_additional_trace": rules_cfg["paper_t17_worked_traces_mapping"]["additional_trace_alongside"],
        "base_rate_counts_relay_test_seed41": base_rates,
        "traces": {},
    }

    md_lines = [
        "# T17 Deterministic Worked Traces (`relay_test`, Fixed Primary Seed 41)",
        "",
        "Selected strictly by the pre-registered rules in `configs/demo_case_rules.json` (committed at `2585cde` **before** opening any test outputs). Every trace records the exact matched rule and fallback tier alongside full `relay_test` base-rate counts and the split-level `E4` citation pass rate (`239/240` across the 4 MA specialists; `299/300` including `B3`).",
        "",
        "## Full `relay_test` Base-Rate Context (n=1,370, Seed 41)",
        f"- Overall `MA_R1` right & `B2_RF_strong_142` wrong: **{base_rates['overall_MA_vs_B2_strong']['MA_right_B2s_wrong']}** · `B2_RF_strong_142` right & `MA_R1` wrong: **{base_rates['overall_MA_vs_B2_strong']['B2s_right_MA_wrong']}**",
        f"- Overall `MA_R1` right & `T41_B3_recalibrated` wrong: **{base_rates['overall_MA_vs_B3']['MA_right_B3_wrong']}** · `T41_B3_recalibrated` right & `MA_R1` wrong: **{base_rates['overall_MA_vs_B3']['B3_right_MA_wrong']}**",
        f"- `E4` exact `1e-6` provenance pass rate (`relay_test`, seed 41): **MA 4 roles = `{base_rates['e4_ma_4roles_total']}`** (`link 60/60`, `congestion 60/60`, `mobility 60/60`, `witness 59/60 [1 trunc]`; `single_agent 60/60`).",
        "",
    ]

    for rule_name, (row, tier_name, pool_name) in selections_raw.items():
        if row is None:
            traces_out["traces"][rule_name] = {"matched": False, "matched_tier": "tier_2_fallback_explicit_tamper_test"}
            continue
        cid = row["case_id"]
        case = cases_by_id[cid]
        in_e4 = cid in e4_cids
        role_details = {}
        for r in ROLES:
            view = EVIDENCE_TOOLS[r](case)
            det = {
                "coverage_fraction": view["coverage"]["fraction"],
                "coverage": view["coverage"],
                "missing_fields": [k for k, v in view.get("fields", {}).items() if isinstance(v, dict) and v.get("status") not in ("available", None)],
            }
            if r in probs_by_task and cid in probs_by_task[r]:
                p6 = probs_by_task[r][cid]
                p3 = p6_to_p3(np.array([[p6[k] for k in CLASS_CODES]], dtype=np.float64))[0]
                det["probs_3way"] = {"benign": round(float(p3[0]), 4), "insufficient_evidence": round(float(p3[1]), 4), "malicious": round(float(p3[2]), 4)}
                det["probs_6way"] = {k: round(float(v), 4) for k, v in p6.items()}
            if in_e4:
                g = gen_by_task[r][cid]
                det["e4_sampled"] = True
                det["all_citations_verified_1e6"] = g["all_citations_verified_1e6"]
                det["truncated"] = g["truncated"]
                det["valid_json"] = g["valid_json"]
                det["citations_passed_1e6"] = f"{g['citations_passed_1e6']}/{g['citations_total']}"
                det["raw_text"] = g["raw_text"]
                det["rationale_note"] = "Fixed class-template text (fine-tuned schema); citations verify exact 1e-6 provenance copying."
            else:
                det["e4_sampled"] = False
                det["note"] = "Citations not sampled for this window (60-case E4 subset); use Live H100 mode to generate."
            role_details[r] = det

        preds_named = {k: INT_TO_CLS[int(v)] for k, v in row["preds"].items()}
        wit_loss = EVIDENCE_TOOLS["witness"](case)["loss_summary"]
        t_rec = {
            "rule_name": rule_name,
            "matched_tier": tier_name,
            "matched_pool": pool_name,
            "case_id": cid,
            "relay": row["relay"],
            "true_class": INT_TO_CLS[int(row["y_int"])],
            "detailed_label": row["detailed_label"],
            "in_e4_60_sample": in_e4,
            "shared_loss_summary": wit_loss,
            "monitor_summary": case.monitor_summary,
            "predictions": preds_named,
            "specialists": role_details,
        }
        traces_out["traces"][rule_name] = t_rec

        md_lines.extend([
            f"## {rule_name} — `{cid}` (Relay `{row['relay']}`)",
            f"- **Matched Rule / Tier:** `{rule_name}` -> **`{tier_name}`** (pool: `{pool_name}`, in 60-case E4 sample: `{in_e4}`)",
            f"- **Ground Truth:** `{t_rec['true_class']}` (`{row['detailed_label']}`)",
            f"- **Shared Loss Summary:** `{wit_loss}`",
            f"- **System Predictions:** `MA_R1={preds_named['T41_MA_R1']}` | `B3={preds_named['T41_B3_recalibrated']}` | `B2_strong={preds_named['B2_RF_strong_142']}` | `B2_plain={preds_named['B2_RF_142']}` | `B1={preds_named['B1_threshold']}`",
            f"- **E3 Role-Removal Predictions:** `-link={preds_named['E3_drop_link']}` | `-congestion={preds_named['E3_drop_congestion']}` | `-mobility={preds_named['E3_drop_mobility']}` | `-witness={preds_named['E3_drop_witness']}`",
            "",
        ])
        for r in ROLES:
            rd = role_details[r]
            p3_s = f"P(B/I/M)=({rd['probs_3way']['benign']:.3f}/{rd['probs_3way']['insufficient_evidence']:.3f}/{rd['probs_3way']['malicious']:.3f})" if "probs_3way" in rd else "P=n/a"
            if rd["e4_sampled"]:
                cit_s = f"E4 verified={rd['all_citations_verified_1e6']} ({rd['citations_passed_1e6']}, trunc={rd['truncated']})"
                raw_compact = rd["raw_text"].replace("\n", " ")
                if len(raw_compact) > 260:
                    raw_compact = raw_compact[:260] + "... [truncated]"
                md_lines.append(f"  - **`{r}`** (cov `{rd['coverage_fraction']:.2f}`, {p3_s}, {cit_s}): `{raw_compact}` *(rationale is fixed class-template text)*")
            else:
                md_lines.append(f"  - **`{r}`** (cov `{rd['coverage_fraction']:.2f}`, {p3_s}): *{rd['note']}*")
        md_lines.append("")

    (out_dir / "worked_traces.json").write_text(json.dumps(traces_out, indent=1) + "\n", encoding="utf-8")
    (out_dir / "worked_traces.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return traces_out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", type=Path, default=OUT_ROOT)
    ap.add_argument("--tables-only", action="store_true", help="Regenerate all 12 Markdown+CSV tables from committed artifacts/test_frozen/ without requiring the course data archive or local model weights.")
    args = ap.parse_args()

    tables_dir = args.output_dir / "tables"
    figs_dir = args.output_dir / "figures"
    args.output_dir.mkdir(parents=True, exist_ok=True)

    build_table1_main_relay_test(tables_dir)
    build_table2_splits_and_verdicts(tables_dir)
    build_table3_confusion_and_detailed_labels(tables_dir)
    e2_data = build_table4_e2_masking(tables_dir)
    build_table5_e3_e4_e5(tables_dir)
    build_table6_e8_scenarios(tables_dir)
    build_table7_cost_and_matched_recall(tables_dir)
    if args.tables_only:
        print("T17_TABLES_ONLY_GENERATION_COMPLETE_OK")
        print("Tables written:", sorted(p.name for p in tables_dir.glob("*.md")))
        return

    generate_figures(figs_dir, e2_data)
    traces = None
    if DEFAULT_ARCHIVE.exists():
        traces = select_deterministic_worked_traces(args.output_dir)

    print("T17_GENERATION_COMPLETE_OK")
    print("Tables written:", sorted(p.name for p in tables_dir.glob("*.md")))
    print("Figures written:", sorted(p.name for p in figs_dir.glob("*.png")))
    if traces is not None:
        print("Deterministic worked traces selected:")
        for rn, tr in traces["traces"].items():
            if tr.get("case_id"):
                print(f"  {rn:38s}: {tr['case_id']} ({tr['detailed_label']}) | tier={tr['matched_tier']} | in_e4={tr['in_e4_60_sample']} | MA={tr['predictions']['T41_MA_R1']} B3={tr['predictions']['T41_B3_recalibrated']} B2s={tr['predictions']['B2_RF_strong_142']} B2={tr['predictions']['B2_RF_142']}")
    else:
        print("Worked traces skipped (course archive not present at artifacts/local/relay-data-v1/relay-split-v1.zip).")


if __name__ == "__main__":
    main()
