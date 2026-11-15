"""Compare witness-gate eligibility on the supplied training split only."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.data import iter_cases
from iov_diagnosis.decision import load_policy, witness_gate
from iov_diagnosis.scoring import LABELS, load_truth


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/refinements/witness_policy_comparison.json")
    args = parser.parse_args()
    policy = load_policy()
    old_policy = {**policy, "allow_local_monitor": False}
    truth = {row["case_id"]: row["diagnosis"] for row in load_truth(args.archive, "medium_train")}
    counts = {label: Counter(total=0, neighbors_only_pass=0, local_and_neighbors_pass=0, gained=0, lost=0)
              for label in LABELS}
    neighbor_counts = Counter()
    for case in iter_cases(args.archive, "medium_train"):
        label = truth[case.case_id]
        before = witness_gate(case, old_policy)["passed"]
        after = witness_gate(case, policy)["passed"]
        row = counts[label]
        row["total"] += 1
        row["neighbors_only_pass"] += before
        row["local_and_neighbors_pass"] += after
        row["gained"] += after and not before
        row["lost"] += before and not after
        neighbor_counts[case.monitor_summary["distinct_identified_monitors"]] += 1
    with args.archive.open("rb") as source:
        archive_hash = hashlib.file_digest(source, "sha256").hexdigest()
    report = {
        "task": "T24", "split": "medium_train", "purpose": "gate eligibility only",
        "model_calls": 0, "final_test_scoring_performed": False,
        "archive_sha256": archive_hash,
        "policy_sha256": hashlib.sha256((ROOT / "configs/decision_policy.json").read_bytes()).hexdigest(),
        "policy": policy, "comparison_policy": old_policy,
        "neighbor_monitor_counts": dict(neighbor_counts),
        "label_counts": {label: dict(row) for label, row in counts.items()},
        "interpretation": "Passing is permission for later arbitration, not a malicious prediction or detection rate.",
    }
    write_json(args.output, report)
    print(json.dumps(report["label_counts"], indent=2))
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
