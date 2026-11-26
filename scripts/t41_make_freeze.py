"""Generate the committed T13 Freeze Manifest and per-seed freeze records before ANY test partition is opened.

Strictly reads ONLY:
  - committed code files & configs (hashed via SHA-256),
  - committed Validation Pass 2 artifacts (frozen_candidate_manifest.json, selected_thresholds_relay_validation.json,
    and relay_validation role probabilities for E5_equal_mean_prob threshold selection),
  - partition member SHA-256 hashes inside DEFAULT_ARCHIVE verified against materialization_audit.json
    (NEVER reads or inspects any test partition row content!).
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402
from scripts.t41_eval_split import (  # noqa: E402
    CLS_TO_INT,
    load_jsonl_map,
    load_scoring_metadata_for_split,
    p6_to_p3,
    select_far_threshold_exact,
    sha256_file,
)
from scripts.t41_views import CLASS_CODES  # noqa: E402

AUDIT_PATH = ROOT / "artifacts/split_study/relay_split_v1/materialization_audit.json"
FREEZE_DIR = ROOT / "artifacts/freeze"
ALLOWED_TEST_SPLITS = ["relay_test", "easy_test", "hard_stress_test", "case_heldout_test"]


def git_head():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def compute_e5_val_thresholds(val_infer_roots):
    """Select E5_equal_mean_prob scalar t_mal strictly on relay_validation (FAR <= 0.05) before test freeze."""
    truth_val, _ = load_scoring_metadata_for_split(DEFAULT_ARCHIVE, "relay_validation")
    out = {}
    for sd, infer_dir in val_infer_roots.items():
        by_role = {r: load_jsonl_map(infer_dir / r / "probs.jsonl") for r in ROLES}
        cids = sorted(by_role["link"])
        y = np.array([CLS_TO_INT[truth_val[c]["diagnosis"]] for c in cids], dtype=np.int64)
        p3_mean = sum(
            p6_to_p3(np.array([[by_role[r][c]["probs"][k] for k in CLASS_CODES] for c in cids], dtype=np.float64))
            for r in ROLES
        ) / len(ROLES)
        out[f"seed_{sd}"] = select_far_threshold_exact(p3_mean, y, cap=0.05)
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--val-infer-root", type=Path, default=None, help="Root containing seed_{41,42,43}/eval_relay_validation/infer for E5 threshold selection")
    ap.add_argument("--e5-thresholds-json", type=Path, default=None, help="Precomputed E5 val thresholds JSON (if val infer probs live on cluster)")
    ap.add_argument("--compute-e5-only-out", type=Path, default=None, help="If set, verify archive member hashes + write E5 relay_validation thresholds JSON and exit")
    args = ap.parse_args()

    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    split_hashes = {}
    with zipfile.ZipFile(DEFAULT_ARCHIVE) as zf:
        for sp, info in audit["splits"].items():
            raw = zf.read(info["member"])
            sha = hashlib.sha256(raw).hexdigest()
            nrows = raw.count(b"\n")
            assert sha == info["sha256"], f"Split {sp} SHA mismatch vs materialization_audit.json!"
            assert nrows == info["expected_rows"], f"Split {sp} row count mismatch!"
            split_hashes[sp] = {
                "member": info["member"],
                "expected_rows": nrows,
                "sha256": sha,
                "ordered_sample_ids_sha256": info["ordered_sample_ids_sha256"],
            }

    if args.compute_e5_only_out is not None:
        assert args.val_infer_root is not None
        e5_val_thr = compute_e5_val_thresholds({
            sd: args.val_infer_root / f"seed_{sd}" / "eval_relay_validation" / "infer"
            for sd in (41, 42, 43)
        })
        args.compute_e5_only_out.parent.mkdir(parents=True, exist_ok=True)
        args.compute_e5_only_out.write_text(json.dumps(e5_val_thr, indent=1) + "\n", encoding="utf-8")
        print("ARCHIVE_ALL_6_SPLITS_SHA_VERIFIED_OK")
        print("E5_VAL_THRESHOLDS:", json.dumps(e5_val_thr))
        return

    code_files = [
        "configs/evidence_contract.json",
        "configs/label_mapping.json",
        "configs/experiment_plan_relay.json",
        "configs/scenarios_s1_s6.json",
        "artifacts/dev/t41_final_142_35/split_manifest.json",
        "scripts/t41_views.py",
        "scripts/t41_train_cal.py",
        "scripts/t41_fit_arbiters.py",
        "scripts/t41_eval_split.py",
        "scripts/t41_e2_masking.py",
        "scripts/t41_e5_e8_verdict.py",
        "scripts/strong_rf_control.py",
    ]
    code_hashes = {f: sha256_file(ROOT / f) for f in code_files}

    if args.e5_thresholds_json is not None:
        e5_val_thr = json.loads(args.e5_thresholds_json.read_text(encoding="utf-8"))
    elif args.val_infer_root is not None:
        e5_val_thr = compute_e5_val_thresholds({
            sd: args.val_infer_root / f"seed_{sd}" / "eval_relay_validation" / "infer"
            for sd in (41, 42, 43)
        })
    else:
        raise ValueError("Provide either --val-infer-root or --e5-thresholds-json")

    FREEZE_DIR.mkdir(parents=True, exist_ok=True)
    seeds_info = {}
    for sd in (41, 42, 43):
        fm_path = ROOT / f"artifacts/dev/t41_final_142_35/seed_{sd}/frozen_candidate_manifest.json"
        thr_path = ROOT / f"artifacts/dev/t41_final_142_35/seed_{sd}/val_pass2/selected_thresholds_relay_validation.json"
        rep_path = ROOT / f"artifacts/dev/t41_final_142_35/seed_{sd}/val_pass2/report_relay_validation.json"
        fm_sha = sha256_file(fm_path)
        thr_sha = sha256_file(thr_path)
        rep_sha = sha256_file(rep_path)
        thr_obj = json.loads(thr_path.read_text(encoding="utf-8"))

        per_seed_freeze = {
            "schema": "t13_freeze_record_v1",
            "status": "frozen",
            "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "git_commit": git_head(),
            "seed": sd,
            "is_primary_seed": (sd == 41),
            "allowed_splits": ALLOWED_TEST_SPLITS,
            "frozen_candidate_manifest_sha256": fm_sha,
            "selected_thresholds_relay_validation_sha256": thr_sha,
            "val_pass2_report_sha256": rep_sha,
            "fixed_thresholds": thr_obj,
        }
        (FREEZE_DIR / f"freeze_seed_{sd}.json").write_text(json.dumps(per_seed_freeze, indent=1) + "\n", encoding="utf-8")
        seeds_info[f"seed_{sd}"] = {
            "freeze_record": f"artifacts/freeze/freeze_seed_{sd}.json",
            "frozen_candidate_manifest_sha256": fm_sha,
            "selected_thresholds_relay_validation_sha256": thr_sha,
            "val_pass2_report_sha256": rep_sha,
        }

    master = {
        "schema": "t13_master_freeze_manifest_v1",
        "status": "frozen",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": git_head(),
        "primary_seed": 41,
        "seeds": [41, 42, 43],
        "allowed_splits": ALLOWED_TEST_SPLITS,
        "archive_outer_sha256_local": sha256_file(DEFAULT_ARCHIVE),
        "partition_member_hashes_verified_against_audit": split_hashes,
        "frozen_code_and_config_sha256": code_hashes,
        "seeds_frozen": seeds_info,
        "e5_equal_mean_prob_val_t_mal": e5_val_thr,
        "execution_plan": {
            "relay_test": "all 3 frozen seeds (41, 42, 43) — E1, E3, E4, E5, E8",
            "easy_test": "primary seed 41 — E1, E3, E4, E8",
            "hard_stress_test": "primary seed 41 — E1, E3, E4, E8",
            "case_heldout_test": "primary seed 41 — E1, E3, E4, E8",
            "E2_paired_masking": "primary seed 41 on relay_test at 0%, 25%, 50% paired masking across 12 causal units",
            "verdicts": "Exact evaluation of primary_decision_rule (MA_R1 vs B2_RF_strong_142) and secondary_declared_rule_MA_vs_B3 via scripts/t41_e5_e8_verdict.py",
        },
    }
    master_path = FREEZE_DIR / "t13_freeze_manifest.json"
    master_path.write_text(json.dumps(master, indent=1) + "\n", encoding="utf-8")
    print("T13_FREEZE_MANIFEST_WRITTEN:", master_path)
    print(json.dumps({"seeds": seeds_info, "e5_val_t_mal": e5_val_thr}, indent=2))


if __name__ == "__main__":
    main()
