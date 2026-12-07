"""Export a hash-listed replay bundle for the offline demo app (run on the cluster).

The demo laptop has no GPU and should never unpickle the cluster's scikit-learn models,
so this script gathers everything the demo replays into one folder:

- the frozen specialists' and single agent's 6-way probabilities (unmasked, and the E2
  25% / 50% masked runs when they exist);
- the E4 generated outputs (raw text with citations) for the sampled windows;
- every system's per-window class probabilities and decision at each mask level, computed
  with the exact frozen models and thresholds used by the evaluation scripts;
- the logistic arbiters (T41_MA_R1, T41_B3 recalibrator, E3 role-removal arbiters) as plain
  numbers, so the demo recomputes them live in numpy and checks them against the frozen output;
- the thresholds used for the split.

Labels never enter the bundle. The demo reads them from the archive on the scoring side.
Test splits are refused unless a valid T13 freeze record is supplied.

Example (validation):
  python scripts/demo_export_bundle.py --seed 41 --split relay_validation \
      --eval-dir artifacts/local/t41_final_142_35/seed_41/eval_relay_validation \
      --thresholds-json artifacts/local/t41_final_142_35/seed_41/eval_relay_validation/selected_thresholds_relay_validation.json \
      --output-dir artifacts/local/demo_bundle/seed_41/relay_validation
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, SPLITS, iter_cases  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402

TASKS = (*ROLES, "single_agent")
ARBITER_NAMES = (
    "T41_MA_R1_arbiter",
    "T41_B3_recalibrator",
    "E3_drop_link_arbiter",
    "E3_drop_congestion_arbiter",
    "E3_drop_mobility_arbiter",
    "E3_drop_witness_arbiter",
)
BUNDLE_SCHEMA = "iov_demo_bundle_v1"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def export_logistic_pipeline(pipeline):
    """Turn a StandardScaler + multinomial LogisticRegression pipeline into plain numbers."""
    scaler, lr = pipeline.steps[0][1], pipeline.steps[-1][1]
    classes = [int(c) for c in lr.classes_]
    if classes != [0, 1, 2]:
        raise ValueError(f"Unexpected arbiter classes {classes}; expected [0, 1, 2]")
    if lr.coef_.shape[0] != 3:
        raise ValueError("Expected a 3-class multinomial logistic model")
    return {
        "classes": classes,
        "scaler_mean": [float(x) for x in scaler.mean_],
        "scaler_scale": [float(x) for x in scaler.scale_],
        "coef": [[float(x) for x in row] for row in lr.coef_],
        "intercept": [float(x) for x in lr.intercept_],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--split", choices=SPLITS, required=True)
    ap.add_argument("--run-dir", type=Path, default=None, help="Default: artifacts/local/t41_final_142_35/seed_<seed>")
    ap.add_argument("--eval-dir", type=Path, required=True, help="Unmasked eval output dir holding infer/<task>/")
    ap.add_argument("--e2-dir", type=Path, default=None, help="E2 output dir holding mask_25/ and mask_50/ (optional)")
    ap.add_argument("--thresholds-json", type=Path, required=True, help="Validation-selected thresholds used for this split")
    ap.add_argument("--e5-thresholds-json", type=Path, default=ROOT / "artifacts/freeze/e5_val_thresholds.json")
    ap.add_argument("--freeze-record", type=Path, default=None, help="Required for test splits")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--allow-remote-adapters", action="store_true",
                    help="When exporting locally from downloaded fitted_models + infer outputs (without the 10 GB LoRA weights on disk), verify fitted_models SHA-256s plus every infer_meta.json adapter_sha256 and probs_sha256 against the frozen manifest.")
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()

    # Heavy imports only after argument parsing so --help stays fast.
    import joblib
    from scripts.rich_rf_control import extract_rich_18path_features
    from scripts.strong_rf_control import extract_full_parity_220_features
    from iov_diagnosis.random_forest import extract_features
    from iov_diagnosis.threshold import predict_threshold
    from scripts.t41_e2_masking import mask_case
    from scripts.t41_eval_split import (
        CLASSES3,
        CLS_TO_INT,
        apply_far_threshold_int,
        load_jsonl_map,
        p6_to_p3,
        stack_prob_logprob,
        verify_all_frozen_hashes,
        verify_test_freeze_guard,
    )
    from scripts.t41_views import CLASS_CODES

    run_dir = args.run_dir or ROOT / f"artifacts/local/t41_final_142_35/seed_{args.seed}"
    frozen_path = run_dir / "frozen_candidate_manifest.json"
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    if int(frozen["seed"]) != args.seed:
        raise ValueError(f"Frozen manifest seed {frozen['seed']} != --seed {args.seed}")

    # Same guard as the evaluation scripts: no test split without a matching freeze record.
    verify_test_freeze_guard(args.split, args.freeze_record, frozen_path)
    if args.allow_remote_adapters:
        for name, rec in frozen["fitted_models"].items():
            p = run_dir / rec["relative_path"]
            if sha256_file(p) != rec["sha256"]:
                raise AssertionError(f"Fitted model hash mismatch for {name}: {p}")
    else:
        verify_all_frozen_hashes(run_dir, frozen)

    thresholds = json.loads(args.thresholds_json.read_text(encoding="utf-8"))
    thr_sys = thresholds["systems"]
    b1_cut = float(thresholds["B1_threshold_cutoff"])

    out = args.output_dir
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Output directory {out} is not empty; refusing to overwrite a bundle")
    out.mkdir(parents=True, exist_ok=True)

    raw_cases = [c for c in iter_cases(args.archive, args.split) if c.status != "invalid_input"]
    case_ids = [c.case_id for c in raw_cases]

    def load_model(name):
        return joblib.load(run_dir / frozen["fitted_models"][name]["relative_path"])

    def rf_p3(model, X):
        order = [list(model.classes_).index(c) for c in CLASSES3]
        return model.predict_proba(X)[:, order]

    models = {name: load_model(name) for name in frozen["fitted_models"]}

    # 1. Arbiters as plain numbers.
    arbiters = {}
    for name in ARBITER_NAMES:
        rec = frozen["fitted_models"][name]
        params = export_logistic_pipeline(models[name])
        params["tasks"] = rec.get("roles") or rec.get("roles_kept") or rec.get("tasks")
        params["source_sha256"] = rec["sha256"]
        arbiters[name] = params
    (out / "arbiters.json").write_text(json.dumps(arbiters, indent=1) + "\n", encoding="utf-8")

    # 2. Thresholds.
    shutil.copyfile(args.thresholds_json, out / "thresholds.json")
    if args.e5_thresholds_json and args.e5_thresholds_json.exists():
        e5 = json.loads(args.e5_thresholds_json.read_text(encoding="utf-8"))
        (out / "e5_thresholds.json").write_text(json.dumps(e5.get(f"seed_{args.seed}", e5), indent=1) + "\n", encoding="utf-8")

    # 3. Probabilities and E4 generations per mask level.
    infer_roots = {0: args.eval_dir / "infer"}
    if args.e2_dir is not None:
        for pct in (25, 50):
            root = args.e2_dir / f"mask_{pct}" / "infer"
            if root.exists():
                infer_roots[pct] = root

    masks_available = []
    e4_case_ids = None
    for pct, root in sorted(infer_roots.items()):
        probs = {}
        for task in TASKS:
            tdir = root / task
            meta = json.loads((tdir / "infer_meta.json").read_text(encoding="utf-8"))
            if meta["adapter_sha256"] != frozen["adapters"][task]["adapter_sha256"]:
                raise AssertionError(f"Adapter hash mismatch in {tdir}")
            if "probs_sha256" in meta and sha256_file(tdir / "probs.jsonl") != meta["probs_sha256"]:
                raise AssertionError(f"probs.jsonl hash mismatch in {tdir}")
            probs[task] = load_jsonl_map(tdir / "probs.jsonl")
            missing = set(case_ids) - set(probs[task])
            if missing:
                raise ValueError(f"{len(missing)} windows missing from {tdir}/probs.jsonl")
            mdir = out / f"mask_{pct}"
            mdir.mkdir(exist_ok=True)
            with (mdir / f"probs_{task}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
                for cid in case_ids:
                    row = {"case_id": cid, "probs": probs[task][cid]["probs"]}
                    if "prompt_tokens" in probs[task][cid]:
                        row["prompt_tokens"] = probs[task][cid]["prompt_tokens"]
                    fh.write(json.dumps(row) + "\n")
            if pct == 0 and (tdir / "gen_check.jsonl").exists():
                shutil.copyfile(tdir / "gen_check.jsonl", out / f"gen_check_{task}.jsonl")
                ids = sorted(json.loads(ln)["case_id"] for ln in (tdir / "gen_check.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip())
                e4_case_ids = ids if e4_case_ids is None else e4_case_ids
                if ids != e4_case_ids:
                    raise ValueError(f"E4 sample differs across tasks ({task})")

        # 4. Every system's per-window output at this mask level, from the frozen models.
        cases = [c if pct == 0 else mask_case(c, pct)[0] for c in raw_cases]
        X_base = np.vstack([extract_features(c) for c in cases])
        X_rich = np.vstack([extract_rich_18path_features(c) for c in cases])
        X_220 = np.vstack([extract_full_parity_220_features(c) for c in cases])
        p3 = {
            "T41_MA_R1": models["T41_MA_R1_arbiter"].predict_proba(stack_prob_logprob(probs, case_ids, ROLES)),
            "T41_B3_recalibrated": models["T41_B3_recalibrator"].predict_proba(stack_prob_logprob(probs, case_ids, ("single_agent",))),
            "T41_B3_raw": p6_to_p3(np.array([[probs["single_agent"][c]["probs"][k] for k in CLASS_CODES] for c in case_ids])),
            "B2_RF_142": rf_p3(models["B2_RF_142"], X_base),
            "B2_RF_summary_matched_142": rf_p3(models["B2_RF_summary_matched_142"], X_rich),
            "B2_RF_strong_142": models["B2_RF_strong_142"].predict_proba(X_220),
        }
        for role in ROLES:
            name = f"E3_drop_{role}"
            kept = tuple(r for r in ROLES if r != role)
            p3[name] = models[f"{name}_arbiter"].predict_proba(stack_prob_logprob(probs, case_ids, kept))
        preds = {name: apply_far_threshold_int(v, float(thr_sys[name]["t_mal"])) for name, v in p3.items()}
        preds["B1_threshold"] = np.array([CLS_TO_INT[predict_threshold(c, b1_cut)["diagnosis"]] for c in cases], dtype=np.int64)

        with (out / f"system_outputs_mask_{pct}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for i, cid in enumerate(case_ids):
                fh.write(json.dumps({
                    "case_id": cid,
                    "p3": {k: [round(float(x), 8) for x in v[i]] for k, v in p3.items()},
                    "pred": {k: int(v[i]) for k, v in preds.items()},
                }) + "\n")
        masks_available.append(pct)
        print(f"mask {pct}%: {len(case_ids)} windows exported", flush=True)

    # 5. The exact chat-templated prompt text for the E4 windows, as tokenised in evaluation.
    templated = False
    if e4_case_ids:
        try:
            from transformers import AutoTokenizer
            from scripts.t41_views import build_single_agent_messages, build_specialist_messages
            tokenizer = AutoTokenizer.from_pretrained(frozen["model_id"])
            by_id = {c.case_id: c for c in raw_cases}
            for task in TASKS:
                with (out / f"prompts_e4_{task}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
                    for cid in e4_case_ids:
                        case = by_id[cid]
                        _, msgs = build_single_agent_messages(case) if task == "single_agent" else build_specialist_messages(case, task)
                        text = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
                        fh.write(json.dumps({"case_id": cid, "templated_prompt": text}) + "\n")
            templated = True
        except Exception as err:  # the tokenizer is optional; the demo rebuilds the messages itself
            print(f"Templated prompts skipped: {err}", flush=True)

    files = {p.relative_to(out).as_posix(): sha256_file(p) for p in sorted(out.rglob("*")) if p.is_file()}
    manifest = {
        "templated_prompts_e4": templated,
        "schema": BUNDLE_SCHEMA,
        "synthetic": False,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": git_head(),
        "split": args.split,
        "seed": args.seed,
        "model_id": frozen["model_id"],
        "n_windows": len(case_ids),
        "masks_available": masks_available,
        "e4_case_ids": e4_case_ids or [],
        "frozen_candidate_manifest_sha256": sha256_file(frozen_path),
        "freeze_record_sha256": sha256_file(args.freeze_record) if args.freeze_record else None,
        "thresholds_source": str(args.thresholds_json),
        "files": files,
    }
    (out / "bundle_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"Bundle written to {out} ({len(files)} files, masks {masks_available})")


if __name__ == "__main__":
    main()
