"""Summarise a relay_train development batch: behaviour, cost and outcomes (development only).

Reads committed records and traces of a batch run, joins relay_train labels on the scoring side, and
reports per method: outcome counts by detailed label, execution failures, agent calls, corrections,
debates, per-role validity, abstention and citation verification, runtime and tokens. Refuses any split
other than relay_train.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE  # noqa: E402
from iov_diagnosis.scoring import load_truth, score_predictions  # noqa: E402


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = read(args.run_dir / "run_manifest.json") if (args.run_dir / "run_manifest.json").exists() else {}
    truth = {t["case_id"]: t for t in load_truth(args.archive, "relay_train")}
    by_method = defaultdict(list)
    for path in sorted((args.run_dir / "records").glob("*.json")):
        record = read(path)
        if record["split"] != "relay_train":
            raise SystemExit("Development summaries are limited to relay_train")
        trace_path = args.run_dir / "cases" / record["case_key"] / f"attempt_{record['attempt']:06d}" / "trace.json"
        by_method[record["method"]].append((record, read(trace_path) if trace_path.exists() else {}))

    report = {"run_dir": str(args.run_dir), "run_id": manifest.get("run_id"), "status": manifest.get("status"),
              "purpose": "relay_train development pilot; not a validation or test result", "methods": {}}
    for method, items in sorted(by_method.items()):
        ids = [r["case_id"] for r, _ in items]
        metrics, _ = score_predictions([truth[i] for i in ids], [r for r, _ in items])
        outcome = defaultdict(Counter)
        for record, _ in items:
            outcome[truth[record["case_id"]]["detailed_label"]][record["diagnosis"] or record["execution_status"]] += 1
        entry = {"cases": len(items), "macro_f1": metrics["macro_f1"],
                 "false_accusations": metrics["false_accusation_rate"], "coverage": metrics["coverage"],
                 "insufficient": metrics["insufficient_evidence_rate"], "failures": metrics["failure_reasons"],
                 "confusion": metrics["confusion_matrix"], "outcome_by_detailed_label": {k: dict(v) for k, v in sorted(outcome.items())},
                 "runtime_s": {"mean": statistics.mean(r["runtime_s"] for r, _ in items),
                               "max": max(r["runtime_s"] for r, _ in items),
                               "total": sum(r["runtime_s"] for r, _ in items)},
                 "agent_calls": {"mean": statistics.mean(r["agent_calls"] for r, _ in items), "max": max(r["agent_calls"] for r, _ in items)},
                 "prompt_tokens_mean": statistics.mean(r["prompt_tokens"] or 0 for r, _ in items),
                 "completion_tokens_mean": statistics.mean(r["completion_tokens"] or 0 for r, _ in items)}
        if method in ("collaborative", "verifier_off"):
            roles = defaultdict(Counter)
            verification = defaultdict(list)
            corrections = debates = triaged = 0
            decisions = Counter()
            for record, trace in items:
                if (trace.get("decision") or {}).get("triaged"):
                    triaged += 1
                    continue
                corrections += len(trace.get("corrections", []))
                debates += trace.get("debate_rounds", 0)
                decisions[(trace.get("decision") or {}).get("justification")] += 1
                for attempt in trace.get("attempts", []):
                    t = attempt.get("trace") or {}
                    roles[attempt["role"] + ":" + attempt["phase"]][t.get("execution_status")] += 1
                for role, v in (trace.get("verified_reports") or {}).items():
                    verification[role].append(v.get("verification"))
                    roles[role + ":final"]["assessed" if v.get("assessed") else "not_assessed"] += 1
                    roles[role + ":final"]["score>=0.5" if v.get("score", 0) >= 0.5 else "score<0.5"] += 1
            entry.update(triaged=triaged, corrections=corrections, debate_rounds=debates,
                         decision_reasons=dict(decisions), attempts_by_role_phase={k: dict(v) for k, v in sorted(roles.items())},
                         mean_verification={k: statistics.mean(x for x in v if x is not None) for k, v in verification.items() if v})
        report["methods"][method] = entry
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for method, entry in report["methods"].items():
        print(method, "n", entry["cases"], "F1", round(entry["macro_f1"], 3), "FA", entry["false_accusations"]["numerator"], "/",
              entry["false_accusations"]["denominator"], "cov", round(entry["coverage"]["value"], 2),
              "calls", round(entry["agent_calls"]["mean"], 1), "rt", round(entry["runtime_s"]["mean"], 1), entry["failures"])


if __name__ == "__main__":
    main()
