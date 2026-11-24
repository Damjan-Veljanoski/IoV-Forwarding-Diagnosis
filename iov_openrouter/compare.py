"""Evaluation-only: compare methods on one merged run (paired counts, per-label accuracy, intervals).

Never imported by inference. Reads a directory written by iov_openrouter.merge
and the truth labels of the same archive.
"""

import argparse
from math import comb
from pathlib import Path
import random
import sys
import zipfile

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import read
from iov_diagnosis.data import ROOT
from iov_diagnosis.diagnose import digest
from iov_diagnosis.ollama import strict_json
from iov_diagnosis.scoring import load_truth, score_predictions


def exact_mcnemar(only_first, only_second):
    """Two-sided exact binomial test on the discordant pairs."""
    n, k = only_first + only_second, min(only_first, only_second)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def compare(merged, archive, repetition=0, resamples=2000, seed=42):
    merged = Path(merged)
    manifest = read(merged / "merge_manifest.json")
    if digest(archive) != manifest["archive_sha256"]:
        raise ValueError("Archive differs from the merged run's archive")
    rows = [strict_json(line) for line in (merged / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
    case_ids = {r["case_id"] for r in rows}
    truth = [t for t in load_truth(archive, manifest["split"]) if t["case_id"] in case_ids]
    methods = manifest["common_protocol"]["methods"]
    by_method = {m: {r["case_id"]: r for r in rows if r["method"] == m and r["repetition"] == (repetition if any(
        x["method"] == m and x["repetition"] == repetition for x in rows) else 0)} for m in methods}

    def outcome(method, case_id):
        record = by_method[method].get(case_id)
        return record["diagnosis"] if record and record["execution_status"] == "completed" else "failure"
    labels = sorted({t["detailed_label"] for t in truth})
    per_label = {m: {label: {"correct": sum(outcome(m, t["case_id"]) == t["diagnosis"] for t in truth if t["detailed_label"] == label),
                             "total": sum(t["detailed_label"] == label for t in truth),
                             "outcomes": {o: sum(outcome(m, t["case_id"]) == o for t in truth if t["detailed_label"] == label)
                                          for o in ("benign", "malicious", "insufficient_evidence", "failure")}}
                     for label in labels} for m in methods}
    pairs = {}
    for i, first in enumerate(methods):
        for second in methods[i + 1:]:
            a = [outcome(first, t["case_id"]) == t["diagnosis"] for t in truth]
            b = [outcome(second, t["case_id"]) == t["diagnosis"] for t in truth]
            only_first, only_second = sum(x and not y for x, y in zip(a, b)), sum(y and not x for x, y in zip(a, b))
            pairs[f"{first} vs {second}"] = {"both_correct": sum(x and y for x, y in zip(a, b)), "only_first": only_first,
                                             "only_second": only_second, "neither": sum(not x and not y for x, y in zip(a, b)),
                                             "same_outcome": sum(outcome(first, t["case_id"]) == outcome(second, t["case_id"]) for t in truth),
                                             "exact_mcnemar_p": exact_mcnemar(only_first, only_second)}
    generator = random.Random(seed)
    samples = {m: [] for m in methods}
    for _ in range(resamples):
        drawn = [truth[generator.randrange(len(truth))] for _ in truth]
        renamed = [{**t, "case_id": f"{index}"} for index, t in enumerate(drawn)]
        for m in methods:
            predictions = [{"case_id": f"{index}", "split": t["split"], "execution_status": "completed" if outcome(m, t["case_id"]) != "failure" else "failed",
                            "diagnosis": outcome(m, t["case_id"]) if outcome(m, t["case_id"]) != "failure" else None} for index, t in enumerate(drawn)]
            samples[m].append(score_predictions(renamed, predictions)[0]["macro_f1"])

    def interval(values):
        ordered = sorted(values)
        return [ordered[int(.025 * len(ordered))], ordered[int(.975 * len(ordered)) - 1]]
    intervals = {m: interval(samples[m]) for m in methods}
    differences = {f"{first} minus {second}": interval([x - y for x, y in zip(samples[first], samples[second])])
                   for i, first in enumerate(methods) for second in methods[i + 1:]}
    return {"split": manifest["split"], "cases": len(truth), "repetition": repetition, "methods": methods,
            "per_detailed_label": per_label, "paired_correctness": pairs,
            "macro_f1_bootstrap_95": intervals, "macro_f1_difference_bootstrap_95": differences,
            "bootstrap": {"resamples": resamples, "seed": seed, "unit": "case", "note": "Percentile intervals over cases; development estimates, not held-out performance."},
            "merge_manifest_sha256": digest(merged / "merge_manifest.json"), "tool_sha256": digest(Path(__file__))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--merged", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("Use a new output path")
        write_json(args.output, compare(args.merged, args.archive))
        print(f"Comparison saved to {args.output}")
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Comparison failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
