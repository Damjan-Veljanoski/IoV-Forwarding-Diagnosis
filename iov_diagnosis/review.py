"""Review externally supplied specialist reports against one case's evidence."""

import argparse
import json
from pathlib import Path
import sys
import zipfile

from .artifacts import write_json
from .data import SPLITS, DEFAULT_ARCHIVE, DEFAULT_TRAIN_SPLIT, DEFAULT_POLICY, ROOT, load_case
from .decision import diagnose_reports, load_policy
from .ledger import MockLedger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=SPLITS, default=DEFAULT_TRAIN_SPLIT)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reward", type=float, default=1.0, help="Simulated reward units for this window.")
    args = parser.parse_args()
    try:
        if args.output.resolve() in {args.archive.resolve(), args.reports.resolve(), args.policy.resolve()}:
            raise ValueError("Review output would overwrite an input")
        policy = load_policy(args.policy)
        raw = json.loads(args.reports.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("reports"), dict) or not isinstance(raw.get("origin"), str):
            raise ValueError("Reports file requires origin and a reports object")
        if raw.get("execution_status", "completed") != "completed":
            raise ValueError("Cannot replay a failed specialist execution as a substantive verdict")
        if raw.get("case_id", args.case_id) != args.case_id or raw.get("split", args.split) != args.split:
            raise ValueError("Reports belong to a different case or split")
        case = load_case(args.archive, args.split, args.case_id)
        result = diagnose_reports(case, raw["reports"], policy)
        result.update(report_origin=raw["origin"], policy=policy)
        decision = result["decision"]
        result["simulated_ledger_event"] = MockLedger(policy["ledger_reputation_penalty"]).apply(
            f"{args.split}:{args.case_id}", "case-local-relay", decision["diagnosis"], args.reward,
            decision["execution_status"]
        )
        write_json(args.output, result)
        print(f"{decision['diagnosis']}: review saved to {args.output} (report origin: {raw['origin']})")
        return 1 if decision["execution_status"] != "completed" else 0
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as error:
        print(f"Report review failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
