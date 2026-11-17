"""Correction outcomes and single-agent RSSI reading in a relay_train pilot (development only).

1. For each collaborative role: how many first-round reports needed a correction, how many corrections
   were accepted, and whether the final report was assessed (counted, not assumed).
2. Link specialist first round: citations whose stance contradicts the rule table (direction failures).
3. Single agent (no verifier, no correction): for every RSSI mean it cites, whether its rationale calls the
   link weak while every RSSI mean in its view lies above the weak-link cut; rationales are printed for
   manual reading because B3 citations carry no stance.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.decision import load_policy  # noqa: E402


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    policy = load_policy()
    roles = defaultdict(Counter)
    link_first = Counter()
    extra_calls = Counter()
    single = []
    for path in sorted((args.run_dir / "records").glob("*.json")):
        record = read(path)
        trace = read(args.run_dir / "cases" / record["case_key"] / f"attempt_{record['attempt']:06d}" / "trace.json")
        if record["method"] == "collaborative":
            if (trace.get("decision") or {}).get("triaged"):
                continue
            first = {a["role"]: a for a in trace["attempts"] if a["phase"] == "first"}
            for role, attempt in first.items():
                t = attempt["trace"]
                roles[role]["first_reports"] += 1
                if t.get("execution_status") != "completed":
                    roles[role]["first_failed"] += 1
                elif t["verification"].get("requery"):
                    roles[role]["first_needs_correction"] += 1
                if role == "link" and t.get("execution_status") == "completed":
                    checks = t["verification"]["checks"]
                    link_first["reports"] += 1
                    link_first["citations"] += len(checks)
                    link_first["direction_failures"] += sum(not c["direction"] for c in checks)
                    link_first["reports_with_direction_failure"] += any(not c["direction"] for c in checks)
            for correction in trace.get("corrections", []):
                role = correction["role"]
                roles[role]["corrections"] += 1
                roles[role]["corrections_accepted"] += correction["accepted"]
                extra_calls[role] += 1
                final = (trace.get("verified_reports") or {}).get(role, {})
                roles[role]["corrected_final_assessed"] += bool(final.get("assessed"))
                roles[role]["corrected_final_requery_still"] += bool(final.get("requery"))
        elif record["method"] == "single_agent":
            report = (trace.get("report") or {})
            rssi = {k: v for k, v in ((trace.get("request") or {}).get("messages", [{}, {}])[1].get("content") and
                     json.loads(trace["request"]["messages"][1]["content"])["citation_values"].items()) if "rssi" in k and k.endswith("#mean")}
            single.append({"case_id": record["case_id"], "diagnosis": record["diagnosis"],
                           "all_rssi_means_above_cut": all(v > policy["weak_rssi_dbm"] for v in rssi.values()) if rssi else None,
                           "cited_rssi": [c for c in report.get("evidence_cited", []) if "rssi" in c["field"]],
                           "rationale": report.get("rationale")})
    result = {"purpose": "relay_train pilot development check; counts over the pilot cases observed only",
              "run_dir": str(args.run_dir), "roles": {k: dict(v) for k, v in roles.items()},
              "link_first_round": dict(link_first), "correction_calls": dict(extra_calls), "single_agent": single}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "single_agent"}, indent=1))
    for s in single:
        print("B3", s["case_id"], s["diagnosis"], "rssi>cut:", s["all_rssi_means_above_cut"], "|", (s["rationale"] or "")[:260])


if __name__ == "__main__":
    main()
