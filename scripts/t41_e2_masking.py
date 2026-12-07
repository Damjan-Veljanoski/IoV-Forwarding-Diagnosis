"""T41 Experiment E2: Paired partial-evidence masking (0%, 25%, 50%) across all frozen methods.

Implements Assignment 2 Proposal Table 8 (E2) & Section 8.5:
- Defines 12 logical causal evidence units strictly covering the 18 allowlisted paths in
  configs/evidence_contract.json (window.duration_s always kept for valid window bounds):
    1. local_watchdog_counts (packets_overheard_received + packets_overheard_forwarded)
    2. watchdog_rssi (watchdog_measured_rssi_from_node_dbm_samples)
    3. upstream_rssi (upstream_to_monitored_rssi_dbm_samples)
    4. downstream_rssi (monitored_to_downstream_rssi_dbm_samples)
    5. queue_occupancy (queue_occupancy_percent_samples)
    6. queue_drop (queue_drop_percent)
    7. forwarding_delay (avg_forwarding_delay_ms)
    8. route_changes (observed_route_change_count)
    9. speed (speed_samples_mps)
   10. heading (heading_samples_deg)
   11. queried_counters (upstream_sent_counter + downstream_received_counter)
   12. neighbor_reports (watchdog_reports[] block & monitor_summary)
- Deterministic, label-free paired masking keyed by sha256(f"E2_v1:{mask_pct}:{case_id}"):
    0% -> 0/12 units masked; 25% -> 3/12 units masked; 50% -> 6/12 units masked.
- Every method (B1, B2_RF_*, B2_RF_strong_*, T41_B3_recalibrated, T41_MA_R1) receives the
  EXACT SAME masked EvidenceCase objects.
- Enforces the exact T13 freeze-record guard (verify_test_freeze_guard) before loading any test split.
"""

import argparse
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import sys
import time

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, SPLITS, iter_cases  # noqa: E402
from iov_diagnosis.evidence import REPORTS_PATH, ROLES  # noqa: E402
from iov_diagnosis.random_forest import extract_features  # noqa: E402
from iov_diagnosis.threshold import predict_threshold  # noqa: E402
from scripts.rich_rf_control import extract_rich_18path_features  # noqa: E402
from scripts.strong_rf_control import extract_full_parity_220_features  # noqa: E402
from scripts.t41_eval_split import (  # noqa: E402
    CLASSES3,
    CLS_TO_INT,
    apply_far_threshold_int,
    exact_mcnemar,
    full_metrics_dict,
    load_jsonl_map,
    load_scoring_metadata_for_split,
    p6_to_p3,
    paired_bootstrap_f1_and_acc,
    sha256_file,
    stack_prob_logprob,
    verify_adapter_hash,
    verify_all_frozen_hashes,
    verify_test_freeze_guard,
)
from scripts.t41_views import (  # noqa: E402
    CLASS_CODES,
    build_single_agent_messages,
    build_specialist_messages,
)

# Exact 12 logical causal evidence units covering all 17 substantive allowlisted paths
E2_UNITS = (
    ("local_watchdog_counts", (
        "raw_sources.watchdog_direct_observation.packets_overheard_received",
        "raw_sources.watchdog_direct_observation.packets_overheard_forwarded",
    )),
    ("watchdog_rssi", (
        "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples",
    )),
    ("upstream_rssi", (
        "raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples",
    )),
    ("downstream_rssi", (
        "raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples",
    )),
    ("queue_occupancy", (
        "raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples",
    )),
    ("queue_drop", (
        "raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent",
    )),
    ("forwarding_delay", (
        "raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms",
    )),
    ("route_changes", (
        "raw_sources.watchdog_direct_observation.observed_route_change_count",
    )),
    ("speed", (
        "raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps",
    )),
    ("heading", (
        "raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg",
    )),
    ("queried_counters", (
        "raw_sources.other_watchdog_query.upstream_sent_counter",
        "raw_sources.other_watchdog_query.downstream_received_counter",
    )),
    ("neighbor_reports", (REPORTS_PATH,)),
)
UNIT_NAMES = tuple(u[0] for u in E2_UNITS)
UNIT_TO_PATHS = dict(E2_UNITS)


def select_masked_units(case_id, mask_pct, salt="E2_v1"):
    """Deterministic, label-free paired selection of masked evidence units for one case."""
    if mask_pct == 0:
        return ()
    if mask_pct not in (25, 50):
        raise ValueError(f"Unsupported mask_pct={mask_pct}; expected 0, 25, or 50")
    k = (len(UNIT_NAMES) * mask_pct) // 100  # 3 for 25%, 6 for 50%
    digest = hashlib.sha256(f"{salt}:{mask_pct}:{case_id}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    chosen = sorted(rng.sample(UNIT_NAMES, k))
    return tuple(chosen)


def mask_case(case, mask_pct, salt="E2_v1"):
    """Return a deep-copied EvidenceCase with the paired masked units set cleanly to missing/None."""
    if mask_pct == 0:
        return case, ()
    masked_units = select_masked_units(case.case_id, mask_pct, salt=salt)
    masked_paths = set()
    mask_neighbors = False
    for u in masked_units:
        if u == "neighbor_reports":
            mask_neighbors = True
        else:
            masked_paths.update(UNIT_TO_PATHS[u])

    new_observations = {}
    for role in ROLES:
        new_obs = []
        for item in case.observations[role]:
            ref = item["reference"]
            if ref in masked_paths:
                it = deepcopy(item)
                it["status"] = "missing"
                it["value"] = None
                it.pop("summary", None)
                it.pop("time_basis", None)
                new_obs.append(it)
            elif mask_neighbors and (REPORTS_PATH in ref):
                continue
            else:
                new_obs.append(deepcopy(item))
        if mask_neighbors and role == "witness":
            for suffix, unit in (
                ("packets_overheard_received", "packets"),
                ("packets_overheard_forwarded", "packets"),
                ("avg_rssi_from_monitored_node_dbm", "dBm"),
                ("report_age_s", "s"),
            ):
                new_obs.append({
                    "reference": f"{REPORTS_PATH}[].{suffix}",
                    "status": "missing",
                    "unit": unit,
                    "provenance": "neighbor_watchdog",
                    "value": None,
                })
        new_observations[role] = new_obs

    new_monitor_summary = (
        {
            "reference": REPORTS_PATH,
            "status": "missing",
            "report_count": None,
            "distinct_identified_monitors": None,
            "unidentified_reports": 0,
            "duplicate_identified_reports": 0,
        }
        if mask_neighbors
        else deepcopy(case.monitor_summary)
    )
    new_case = replace(case, observations=new_observations, monitor_summary=new_monitor_summary)
    return new_case, masked_units


def run_infer_phase(args):
    verify_test_freeze_guard(args.split, args.freeze_record, args.frozen_manifest)
    if args.mask_pct not in (25, 50):
        raise ValueError("--phase infer is for --mask-pct 25 or 50 (0% reuses unmasked eval outputs)")

    import torch
    import torch.nn.functional as F
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    frozen = json.loads(args.frozen_manifest.read_text(encoding="utf-8"))
    adapter_dir = verify_adapter_hash(args.run_dir, frozen, args.task)

    out_dir = args.output_dir / f"mask_{args.mask_pct}" / "infer" / args.task
    out_dir.mkdir(parents=True, exist_ok=True)
    probs_path = out_dir / "probs.jsonl"
    meta_path = out_dir / "infer_meta.json"

    raw_cases = [c for c in iter_cases(args.archive, args.split) if c.status != "invalid_input"]
    if probs_path.exists() and meta_path.exists() and len(probs_path.read_text(encoding="utf-8").splitlines()) == len(raw_cases):
        old_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if old_meta.get("adapter_sha256") == frozen["adapters"][args.task]["adapter_sha256"]:
            print(f"SKIP E2 infer {args.split} mask={args.mask_pct}% {args.task}: already complete", flush=True)
            return

    t0 = time.perf_counter()
    model_id = frozen["model_id"]
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    class_ids = [tokenizer.encode(code, add_special_tokens=False)[0] for code in CLASS_CODES]
    class_ids_t = torch.tensor(class_ids, dtype=torch.long, device="cuda")

    examples = []
    for c in raw_cases:
        mc, _ = mask_case(c, args.mask_pct)
        if args.task == "single_agent":
            _, msgs = build_single_agent_messages(mc)
        else:
            _, msgs = build_specialist_messages(mc, args.task)
        txt = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        p_ids = tokenizer.encode(txt, add_special_tokens=False)
        examples.append({"case_id": c.case_id, "p_ids": p_ids})

    base = AutoModelForCausalLM.from_pretrained(
        model_id, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    model = PeftModel.from_pretrained(base, adapter_dir)
    model.eval()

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

    meta = {
        "split": args.split,
        "mask_pct": args.mask_pct,
        "task": args.task,
        "adapter_sha256": frozen["adapters"][args.task]["adapter_sha256"],
        "probs_sha256": sha256_file(probs_path),
        "n_windows": len(examples),
        "forward_eval_seconds": fwd_s,
        "total_infer_seconds": round(time.perf_counter() - t0, 2),
    }
    meta_path.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print("E2_INFER_DONE:", json.dumps(meta), flush=True)


def run_score_phase(args):
    verify_test_freeze_guard(args.split, args.freeze_record, args.frozen_manifest)
    frozen = json.loads(args.frozen_manifest.read_text(encoding="utf-8"))
    verify_all_frozen_hashes(args.run_dir, frozen)
    fixed_thr = json.loads(args.thresholds_json.read_text(encoding="utf-8"))

    truth, relays = load_scoring_metadata_for_split(args.archive, args.split)
    raw_cases = [c for c in iter_cases(args.archive, args.split) if c.status != "invalid_input"]
    case_ids = [c.case_id for c in raw_cases]
    y_int = np.array([CLS_TO_INT[truth[c]["diagnosis"]] for c in case_ids], dtype=np.int64)
    detailed = np.array([truth[c]["detailed_label"] for c in case_ids])
    groups = np.array([relays[c] for c in case_ids])

    def load_model(name):
        return joblib.load(args.run_dir / frozen["fitted_models"][name]["relative_path"])

    def rf_p3(model, X):
        order = [list(model.classes_).index(c) for c in CLASSES3]
        return model.predict_proba(X)[:, order]

    m_ma = load_model("T41_MA_R1_arbiter")
    m_b3 = load_model("T41_B3_recalibrator")
    m_rf142 = load_model("B2_RF_142")
    m_rfr142 = load_model("B2_RF_summary_matched_142")
    m_rfs142 = load_model("B2_RF_strong_142")
    m_rf177 = load_model("B2_RF_177")
    m_rfs177 = load_model("B2_RF_strong_177")

    b1_cut = float(fixed_thr["B1_threshold_cutoff"])
    thr_sys = fixed_thr["systems"]

    by_mask = {}
    for pct in (0, 25, 50):
        masked_cases = [mask_case(c, pct)[0] for c in raw_cases]
        infer_root = args.unmasked_eval_dir / "infer" if pct == 0 else (args.output_dir / f"mask_{pct}" / "infer")
        infer_probs = {}
        for task in (*ROLES, "single_agent"):
            tdir = infer_root / task
            meta = json.loads((tdir / "infer_meta.json").read_text(encoding="utf-8"))
            assert meta["adapter_sha256"] == frozen["adapters"][task]["adapter_sha256"]
            infer_probs[task] = load_jsonl_map(tdir / "probs.jsonl")

        X_base = np.vstack([extract_features(c) for c in masked_cases])
        X_rich = np.vstack([extract_rich_18path_features(c) for c in masked_cases])
        X_220 = np.vstack([extract_full_parity_220_features(c) for c in masked_cases])

        b1_pred = np.array([CLS_TO_INT[predict_threshold(c, b1_cut)["diagnosis"]] for c in masked_cases], dtype=np.int64)
        p3_map = {
            "T41_MA_R1": m_ma.predict_proba(stack_prob_logprob(infer_probs, case_ids, ROLES)),
            "T41_B3_recalibrated": m_b3.predict_proba(stack_prob_logprob(infer_probs, case_ids, ("single_agent",))),
            "T41_B3_raw": p6_to_p3(np.array([[infer_probs["single_agent"][c]["probs"][k] for k in CLASS_CODES] for c in case_ids])),
            "B2_RF_142": rf_p3(m_rf142, X_base),
            "B2_RF_summary_matched_142": rf_p3(m_rfr142, X_rich),
            "B2_RF_strong_142": m_rfs142.predict_proba(X_220),
            "B2_RF_177": rf_p3(m_rf177, X_base),
            "B2_RF_strong_177": m_rfs177.predict_proba(X_220),
        }

        preds = {"B1_threshold": b1_pred}
        metrics = {"B1_threshold": full_metrics_dict(y_int, b1_pred, detailed, groups)}
        for name, p3 in p3_map.items():
            pred = apply_far_threshold_int(p3, float(thr_sys[name]["t_mal"]))
            preds[name] = pred
            m = full_metrics_dict(y_int, pred, detailed, groups)
            # Add selective accuracy on decided (benign/malicious) cases per Proposal Table 7 & H2
            dec = (pred != 1)
            dec_n = int(dec.sum())
            dec_ok = int(((pred == y_int) & dec).sum())
            m["selective_accuracy_on_decided"] = f"{dec_ok}/{dec_n} ({100*dec_ok/max(dec_n,1):.2f}%)"
            metrics[name] = m

        paired = {}
        for comp in ("B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated"):
            paired[f"T41_MA_R1_vs_{comp}"] = {
                "relay_bootstrap": paired_bootstrap_f1_and_acc(y_int, preds["T41_MA_R1"], preds[comp], groups),
                "mcnemar": exact_mcnemar(y_int, preds["T41_MA_R1"], preds[comp]),
            }

        by_mask[f"mask_{pct}pct"] = {
            "mask_pct": pct,
            "units_masked_per_window": f"{(len(UNIT_NAMES)*pct)//100}/{len(UNIT_NAMES)}",
            "systems": metrics,
            "paired_vs_T41_MA_R1": paired,
        }

    report = {
        "schema": "t41_e2_masking_report_v1",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "split": args.split,
        "seed": frozen["seed"],
        "n_windows": len(case_ids),
        "n_relays": int(len(set(groups.tolist()))),
        "e2_units": list(UNIT_NAMES),
        "thresholds_source": str(args.thresholds_json),
        "frozen_hashes_verified": True,
        "by_mask_level": by_mask,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.output_dir / f"report_e2_masking_{args.split}.json"
    out_path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"=== E2 PAIRED EVIDENCE MASKING ({args.split}, seed={frozen['seed']}) ===")
    for mk in ("mask_0pct", "mask_25pct", "mask_50pct"):
        print(f"  [{mk}]")
        for s in ("B1_threshold", "B2_RF_142", "B2_RF_strong_142", "T41_B3_recalibrated", "T41_MA_R1"):
            m = by_mask[mk]["systems"][s]
            print(f"    {s:22s}: F1={m['macro_f1']:.4f} FA={m['benign_fa']:15s} Rec={m['malicious_detected']:15s} Insuff={m['insufficient_outputs']:16s}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase", choices=("infer", "score"), required=True)
    ap.add_argument("--split", choices=SPLITS, required=True)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--frozen-manifest", type=Path, required=True)
    ap.add_argument("--freeze-record", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--mask-pct", type=int, choices=(0, 25, 50), default=25)
    ap.add_argument("--task", choices=(*ROLES, "single_agent"), default=None)
    ap.add_argument("--eval-batch", type=int, default=32)
    ap.add_argument("--thresholds-json", type=Path, default=None)
    ap.add_argument("--unmasked-eval-dir", type=Path, default=None)
    args = ap.parse_args()

    if args.phase == "infer":
        if not args.task:
            raise ValueError("--task required for --phase infer")
        run_infer_phase(args)
    else:
        if args.thresholds_json is None or args.unmasked_eval_dir is None:
            raise ValueError("--thresholds-json and --unmasked-eval-dir required for --phase score")
        run_score_phase(args)


if __name__ == "__main__":
    main()
