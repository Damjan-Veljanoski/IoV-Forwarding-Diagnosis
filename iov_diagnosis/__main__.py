"""Export a role's evidence for one case without invoking a model."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

from .data import SPLITS, DEFAULT_ARCHIVE, DEFAULT_TRAIN_SPLIT, ROOT, load_case
from .evidence import EVIDENCE_TOOLS
from .artifacts import write_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=SPLITS, default=DEFAULT_TRAIN_SPLIT)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--role", choices=[*EVIDENCE_TOOLS, "all"], default="all")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        case = load_case(args.archive, args.split, args.case_id)
        tools = EVIDENCE_TOOLS if args.role == "all" else {args.role: EVIDENCE_TOOLS[args.role]}
        output = {
            "case_id": case.case_id,
            "split": case.split,
            "source_line": case.line_number,
            "input_status": case.status,
            "contract_sha256": hashlib.sha256((ROOT / "configs/evidence_contract.json").read_bytes()).hexdigest(),
            "tool_actions": [{"tool": f"inspect_{role}", "status": "completed"} for role in tools],
            "evidence": {role: tool(case) for role, tool in tools.items()},
        }
        if case.error:
            output["error"] = case.error
        text = json.dumps(output, indent=2, allow_nan=False) + "\n"
        if args.output:
            if args.output.resolve() == args.archive.resolve():
                raise ValueError("Output path points to the source archive")
            write_text(args.output, text)
            print(f"{case.status}: evidence saved to {args.output}")
        else:
            print(text, end="")
        return 1 if case.status == "invalid_input" else 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Evidence export failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
