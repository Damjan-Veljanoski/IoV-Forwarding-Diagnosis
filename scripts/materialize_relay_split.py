"""Reconstruct artifacts/local/relay-data-v1/relay-split-v1.zip from the course archive.

Reads only sample_id and raw JSONL bytes to rebuild all six study partitions and verifies
every partition's row count, ordered_sample_ids_sha256 and member sha256 against
artifacts/split_study/relay_split_v1/materialization_audit.json. Never inspects labels or
telemetry of any test partition.
"""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
AUDIT_PATH = ROOT / "artifacts/split_study/relay_split_v1/materialization_audit.json"
CASE_LISTS_PATH = ROOT / "artifacts/random_forest/relay_regularization/case_lists.json"
DEFAULT_SOURCE = ROOT / "Monitoring-Dataset 2.zip"
DEFAULT_OUTPUT = ROOT / "artifacts/local/relay-data-v1/relay-split-v1.zip"
MEDIUM_SOURCES = ("medium_train", "medium_validation", "medium_test")
CHALLENGE_SPLITS = ("easy_test", "hard_stress_test", "case_heldout_test")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--audit", type=Path, default=AUDIT_PATH)
    parser.add_argument("--case-lists", type=Path, default=CASE_LISTS_PATH)
    args = parser.parse_args()

    audit = json.loads(args.audit.read_text(encoding="utf-8"))
    case_lists = json.loads(args.case_lists.read_text(encoding="utf-8"))
    train_ids = case_lists["relay_train"]
    val_ids = case_lists["relay_validation"]
    known = set(train_ids) | set(val_ids)

    rows, ordered_all = {}, []
    payloads = {}
    with zipfile.ZipFile(args.source) as src:
        for split in MEDIUM_SOURCES:
            with src.open(f"Monitoring-Dataset/{split}_sft.jsonl") as handle:
                for line in handle:
                    cid = json.loads(line)["sample_id"]
                    if cid in rows:
                        raise ValueError(f"Duplicate sample_id in source archive: {cid}")
                    rows[cid] = line
                    ordered_all.append(cid)
        for split in CHALLENGE_SPLITS:
            member = audit["splits"][split]["member"]
            raw = src.read(member)
            ids = [json.loads(line)["sample_id"] for line in raw.splitlines(keepends=True)]
            payloads[split] = (member, raw, ids)

    test_ids = [cid for cid in ordered_all if cid not in known]
    for split, ids in (("relay_train", train_ids), ("relay_validation", val_ids), ("relay_test", test_ids)):
        member = audit["splits"][split]["member"]
        raw = b"".join(rows[cid] for cid in ids)
        payloads[split] = (member, raw, ids)

    # Verify every partition strictly against materialization_audit.json before writing.
    for split, spec in audit["splits"].items():
        member, raw, ids = payloads[split]
        if len(ids) != spec["expected_rows"]:
            raise ValueError(f"{split}: expected {spec['expected_rows']} rows, got {len(ids)}")
        if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError(f"{split}: member sha256 mismatch")
        if hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest() != spec["ordered_sample_ids_sha256"]:
            raise ValueError(f"{split}: ordered_sample_ids_sha256 mismatch")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for split in audit["splits"]:
            member, raw, _ = payloads[split]
            info = zipfile.ZipInfo(member, date_time=(2026, 11, 17, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, raw)

    archive_sha = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(json.dumps({
        "output": args.output.relative_to(ROOT).as_posix() if args.output.resolve().is_relative_to(ROOT) else str(args.output),
        "all_6_member_sha256_verified": True,
        "all_6_ordered_ids_sha256_verified": True,
        "archive_sha256": archive_sha,
        "audit_archive_sha256_exact_match": archive_sha == audit["archive_sha256"],
    }, indent=2))


if __name__ == "__main__":
    main()
