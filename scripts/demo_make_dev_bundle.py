"""Build a SYNTHETIC development bundle so the demo app can be built and tested without the cluster.

Everything model-related in this bundle is fake: probabilities are drawn from the labels plus noise,
the random-forest and B1 decisions are noisy copies of the labels, and the generated citations are
written from the deterministic citation targets. The bundle is marked "synthetic": true.
The real telemetry windows come from relay_train or relay_validation only.

Example:
  python scripts/demo_make_dev_bundle.py --split relay_validation --output-dir artifacts/local/demo_bundle/dev_synthetic
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, VALIDATION_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES  # noqa: E402
from scripts.demo_export_bundle import BUNDLE_SCHEMA, export_logistic_pipeline, sha256_file  # noqa: E402

CLASS_CODES = ("N", "L", "C", "B", "S", "U")
TASKS = (*ROLES, "single_agent")
SYSTEMS_NOISY = ("B2_RF_142", "B2_RF_summary_matched_142", "B2_RF_strong_142", "B1_threshold")


def softmax(x):
    x = x - x.max()
    e = np.exp(x)
    return e / e.sum()


def fake_p6(rng, code, strength):
    logits = rng.normal(0.0, 1.0, 6)
    logits[CLASS_CODES.index(code)] += strength
    return {k: round(float(v), 6) for k, v in zip(CLASS_CODES, softmax(logits))}


def build(split, archive, out, n_limit=None, seed=7):
    # Imported here so the module imports stay light for tests that only need build().
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from scripts.t41_e2_masking import mask_case
    from scripts.t41_eval_split import apply_far_threshold_int, load_scoring_metadata_for_split, p6_to_p3, stack_prob_logprob
    from scripts.t41_views import ROLE_RATIONALE, multi_view_citations_target, own_view_citations_target

    if split not in (TRAIN_SPLIT, VALIDATION_SPLIT):
        raise ValueError("Synthetic bundles may only use relay_train or relay_validation")
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(seed)
    cases = [c for c in iter_cases(archive, split) if c.status != "invalid_input"]
    if n_limit:
        cases = cases[:n_limit]
    case_ids = [c.case_id for c in cases]
    truth, _ = load_scoring_metadata_for_split(archive, split)
    code_of = {"honest_normal": "N", "honest_link_degradation": "L", "honest_congestion_full_queue": "C",
               "malicious_blackhole": "B", "malicious_selective_forwarding": "S", "uncertain_needs_more_evidence": "U"}
    y = np.array([{"benign": 0, "insufficient_evidence": 1, "malicious": 2}[truth[c]["diagnosis"]] for c in case_ids])

    strength = {"link": 1.2, "congestion": 2.4, "mobility": 1.4, "witness": 1.6, "single_agent": 2.6}
    masks = (0, 25, 50)
    probs = {m: {t: {} for t in TASKS} for m in masks}
    for c in case_ids:
        code = code_of[truth[c]["detailed_label"]]
        for t in TASKS:
            for m in masks:
                probs[m][t][c] = fake_p6(rng, code, strength[t] * (1 - m / 120))

    # Arbiters: real sklearn pipelines fitted on the first half (synthetic), exported like the real ones.
    half = max(len(case_ids) // 2, 3)
    cal_ids = case_ids[:half]

    def table(m, ids, tasks):
        return {t: {c: {"probs": probs[m][t][c]} for c in ids} for t in tasks}

    arbiters, fitted = {}, {}
    specs = [("T41_MA_R1_arbiter", ROLES), ("T41_B3_recalibrator", ("single_agent",))]
    specs += [(f"E3_drop_{r}_arbiter", tuple(x for x in ROLES if x != r)) for r in ROLES]
    for name, tasks in specs:
        pipe = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000))
        pipe.fit(stack_prob_logprob(table(0, cal_ids, tasks), cal_ids, tasks), y[:half])
        params = export_logistic_pipeline(pipe)
        params["tasks"] = list(tasks)
        params["source_sha256"] = "synthetic"
        arbiters[name] = params
        fitted[name] = (pipe, tasks)
    (out / "arbiters.json").write_text(json.dumps(arbiters, indent=1) + "\n", encoding="utf-8")

    systems_t = {"T41_MA_R1": 0.45, "T41_B3_recalibrated": 0.5, "T41_B3_raw": 0.55, "B2_RF_142": 0.43,
                 "B2_RF_summary_matched_142": 0.46, "B2_RF_strong_142": 0.4}
    systems_t.update({f"E3_drop_{r}": 0.45 for r in ROLES})
    thresholds = {"split": split, "synthetic": True, "B1_threshold_cutoff": 0.7,
                  "systems": {k: {"t_mal": v} for k, v in systems_t.items()}}
    (out / "thresholds.json").write_text(json.dumps(thresholds, indent=1) + "\n", encoding="utf-8")
    (out / "e5_thresholds.json").write_text(json.dumps({"t_mal": 0.4}, indent=1) + "\n", encoding="utf-8")

    for m in masks:
        mdir = out / f"mask_{m}"
        mdir.mkdir()
        for t in TASKS:
            with (mdir / f"probs_{t}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
                for c in case_ids:
                    fh.write(json.dumps({"case_id": c, "probs": probs[m][t][c]}) + "\n")
        p3 = {}
        for name, (pipe, tasks) in fitted.items():
            system = {"T41_MA_R1_arbiter": "T41_MA_R1", "T41_B3_recalibrator": "T41_B3_recalibrated"}.get(name, name.replace("_arbiter", ""))
            p3[system] = pipe.predict_proba(stack_prob_logprob(table(m, case_ids, tasks), case_ids, tasks))
        p3["T41_B3_raw"] = p6_to_p3(np.array([[probs[m]["single_agent"][c][k] for k in CLASS_CODES] for c in case_ids]))
        for s in SYSTEMS_NOISY[:3]:
            p = np.eye(3)[y] * 2.0 + rng.normal(0, 0.9, (len(y), 3))
            p = np.exp(p) / np.exp(p).sum(axis=1, keepdims=True)
            p3[s] = p
        preds = {s: apply_far_threshold_int(v, systems_t[s]) for s, v in p3.items()}
        flip = rng.random(len(y)) < 0.45
        preds["B1_threshold"] = np.where(flip, rng.integers(0, 3, len(y)), y)
        with (out / f"system_outputs_mask_{m}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for i, c in enumerate(case_ids):
                fh.write(json.dumps({"case_id": c, "p3": {k: [round(float(x), 8) for x in v[i]] for k, v in p3.items()},
                                     "pred": {k: int(v[i]) for k, v in preds.items()}}) + "\n")

    # E4-style generations for a 60-window sample, with one truncated and one tampered output.
    e4 = sorted(random.Random(seed).sample(case_ids, min(60, len(case_ids))))
    by_id = {c.case_id: c for c in cases}
    for t in TASKS:
        with (out / f"gen_check_{t}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for i, c in enumerate(e4):
                case = by_id[c]
                top = max(CLASS_CODES, key=lambda k: probs[0][t][c][k])
                if t == "single_agent":
                    cites = multi_view_citations_target({r: EVIDENCE_TOOLS[r](case) for r in ROLES})
                    rationale = "Single-agent template text."
                else:
                    cites = own_view_citations_target(EVIDENCE_TOOLS[t](case), t)
                    rationale = ROLE_RATIONALE[t][top]
                if t == "witness" and i == 1 and cites:
                    cites = [dict(cites[0], value=round(float(cites[0]["value"]) + 0.01, 6))] + cites[1:]
                text = top + "\n" + json.dumps({"citations": cites, "rationale": rationale})
                truncated = t == "witness" and i == 2
                if truncated:
                    text = text[: max(len(text) - 25, 3)]
                fh.write(json.dumps({"case_id": c, "forward_top1": top, "greedy_top1": top, "token0_match": True,
                                     "truncated": truncated, "all_citations_verified_1e6": not truncated and i != 1,
                                     "raw_text": text}) + "\n")

    files = {p.relative_to(out).as_posix(): sha256_file(p) for p in sorted(out.rglob("*")) if p.is_file()}
    manifest = {"schema": BUNDLE_SCHEMA, "synthetic": True,
                "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "git_commit": "synthetic", "split": split, "seed": 41, "model_id": "SYNTHETIC",
                "n_windows": len(case_ids), "masks_available": list(masks), "e4_case_ids": e4,
                "frozen_candidate_manifest_sha256": None, "freeze_record_sha256": None, "files": files}
    (out / "bundle_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=(TRAIN_SPLIT, VALIDATION_SPLIT), default=VALIDATION_SPLIT)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=None, help="Use only the first N windows")
    args = ap.parse_args()
    out = build(args.split, args.archive, args.output_dir, args.limit)
    print(f"SYNTHETIC development bundle written to {out}")


if __name__ == "__main__":
    main()
