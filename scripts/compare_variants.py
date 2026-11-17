"""Apply a declared variant comparison (artifacts/dev/compare_b15/declaration.json) to two relay_train runs.

Development only: refuses any split other than relay_train. Computes the declared collaborative acceptance
criteria for variant B against variant A on identical case IDs, and reports the non-deciding metrics for
every method in both runs.
"""

import argparse
from collections import Counter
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


def load(run_dir):
    manifest = read(run_dir / "run_manifest.json")
    if manifest["status"] != "complete" or manifest["protocol"]["split"] != "relay_train":
        raise SystemExit(f"{run_dir} is not a complete relay_train run")
    out = {}
    for path in (run_dir / "records").glob("*.json"):
        record = read(path)
        trace = read(run_dir / "cases" / record["case_key"] / f"attempt_{record['attempt']:06d}" / "trace.json")
        out[(record["method"], record["case_id"])] = (record, trace)
    return manifest, out


def summarise(items, truth):
    metrics, _ = score_predictions([truth[c] for c in items], [r for r, _ in items.values()])
    benign = [c for c in items if truth[c]["diagnosis"] == "benign"]
    malicious = [c for c in items if truth[c]["diagnosis"] == "malicious"]
    nontriaged = [(r, t) for r, t in items.values() if not (t.get("decision") or {}).get("triaged") and r["agent_calls"] > 0]
    first_checks = [c for _, t in items.values() for a in t.get("attempts", []) if a.get("phase") == "first"
                    for c in ((a.get("trace") or {}).get("verification") or {}).get("checks", [])]
    corrections = sum(len(t.get("corrections", [])) for _, t in items.values())
    debates = sum(t.get("debate_rounds", 0) for _, t in items.values())
    return {"cases": len(items), "macro_f1": metrics["macro_f1"],
            "false_accusations": sum(items[c][0]["diagnosis"] == "malicious" for c in benign), "benign": len(benign),
            "malicious_detected": sum(items[c][0]["diagnosis"] == "malicious" for c in malicious), "malicious": len(malicious),
            "insufficient": sum(r["diagnosis"] == "insufficient_evidence" for r, _ in items.values()),
            "failures": sum(r["execution_status"] != "completed" for r, _ in items.values()),
            "coverage": metrics["coverage"]["value"],
            "first_round_citations": len(first_checks),
            "first_round_direction_failures": sum(not c["direction"] for c in first_checks),
            "first_round_direction_failure_share": (sum(not c["direction"] for c in first_checks) / len(first_checks)) if first_checks else None,
            "corrections": corrections, "debate_rounds": debates,
            "mean_calls_nontriaged": statistics.mean(r["agent_calls"] for r, _ in nontriaged) if nontriaged else None,
            "mean_runtime_s": statistics.mean(r["runtime_s"] for r, _ in items.values()),
            "mean_prompt_tokens": statistics.mean(r["prompt_tokens"] or 0 for r, _ in items.values()),
            "outcome_by_detailed_label": {label: dict(Counter(items[c][0]["diagnosis"] or items[c][0]["execution_status"]
                                                              for c in items if truth[c]["detailed_label"] == label))
                                          for label in sorted({truth[c]["detailed_label"] for c in items})}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--declaration", type=Path, required=True)
    parser.add_argument("--a", type=Path, required=True)
    parser.add_argument("--b", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    declaration = read(args.declaration)
    cases = read(ROOT / declaration["cases"].split(":")[0])
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, "relay_train")}
    (ma, a), (mb, b) = load(args.a), load(args.b)
    if ma["protocol"]["case_ids"] != cases or mb["protocol"]["case_ids"] != cases:
        raise SystemExit("Runs do not use the declared case list")
    methods = sorted({m for m, _ in a})
    report = {"declaration": declaration, "run_ids": {"A": ma["run_id"], "B": mb["run_id"]}, "methods": {}}
    for method in methods:
        report["methods"][method] = {name: summarise({c: run[(method, c)] for c in cases}, truth) for name, run in (("A", a), ("B", b))}
    ca, cb = report["methods"]["collaborative"]["A"], report["methods"]["collaborative"]["B"]
    criteria = {
        "false accusations B <= A": cb["false_accusations"] <= ca["false_accusations"],
        "malicious detections B >= A - 1": cb["malicious_detected"] >= ca["malicious_detected"] - 1,
        "failures B <= A": cb["failures"] <= ca["failures"],
        "first-round direction failure share B < A": (cb["first_round_direction_failure_share"] or 0) < (ca["first_round_direction_failure_share"] or 0),
        "mean calls per non-triaged window B <= 1.10 x A": cb["mean_calls_nontriaged"] <= 1.10 * ca["mean_calls_nontriaged"],
    }
    report["criteria"] = criteria
    report["decision"] = "adopt_B" if all(criteria.values()) else "keep_A"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for method, pair in report["methods"].items():
        for name in ("A", "B"):
            s = pair[name]
            print(method, name, "F1 %.3f" % s["macro_f1"], "FA %d/%d" % (s["false_accusations"], s["benign"]),
                  "mal %d/%d" % (s["malicious_detected"], s["malicious"]), "insuff", s["insufficient"], "fail", s["failures"],
                  "dirfail", s["first_round_direction_failures"], "/", s["first_round_citations"], "corr", s["corrections"],
                  "calls", None if s["mean_calls_nontriaged"] is None else round(s["mean_calls_nontriaged"], 2),
                  "rt %.1f" % s["mean_runtime_s"], "tok %.0f" % s["mean_prompt_tokens"])
    print(json.dumps(criteria, indent=1), report["decision"])


if __name__ == "__main__":
    main()
