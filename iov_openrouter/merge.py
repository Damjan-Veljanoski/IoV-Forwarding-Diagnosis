"""Evaluation-only: reconcile disjoint OpenRouter batch shards and score the whole case list once.

Never imported by inference. Shard metrics are not averaged; every method is
scored once over the union of cases, with failures kept in the denominators.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
import zipfile

from iov_diagnosis.artifacts import write_json, write_jsonl
from iov_diagnosis.batch import expected_keys, hashed, read, validate_record
from iov_diagnosis.data import ROOT
from iov_diagnosis.diagnose import digest
from iov_diagnosis.ledger import wrongful_loss
from iov_diagnosis.scoring import load_truth, score_predictions

from .transport import summarize_log


def merge(shards, archive, output, expected_cases=None):
    output = Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Use a new/empty output directory")
    shards = [Path(s).resolve() for s in shards]
    if not shards or len(set(shards)) != len(shards) or any(output == s or s in output.parents for s in shards):
        raise ValueError("Give distinct shard directories that do not contain the output")
    reference, cases, records, sources = None, [], [], []
    for folder in shards:
        manifest = read(folder / "run_manifest.json")
        protocol = manifest["protocol"]
        common = {k: v for k, v in protocol.items() if k != "case_ids"}
        reference = reference or common
        if common != reference:
            raise ValueError("Shards differ in split, methods, repetitions, inputs or sources")
        if manifest["status"] != "complete":
            raise ValueError(f"Shard {folder.name} is incomplete; resume it before merging")
        if digest(archive) != protocol["inputs_sha256"]["archive"]:
            raise ValueError("Scoring archive differs from the inference archive")
        hashes = {}
        for entry in expected_keys(protocol["split"], protocol["case_ids"], protocol["methods"], protocol["repeats"]):
            path = folder / "records" / (entry["case_key"] + ".json")
            record = read(path)
            validate_record(folder, record, entry, manifest)
            hashes[entry["case_key"]] = digest(path)
            if manifest["terminal_sha256"].get(entry["case_key"]) != hashes[entry["case_key"]]:
                raise ValueError("Uncommitted or changed terminal record")
            records.append(record)
        if set(manifest["terminal_sha256"]) != set(hashes):
            raise ValueError("Shard manifest lists terminals outside its protocol")
        cases += protocol["case_ids"]
        sources.append({"directory": folder.name, "run_id": manifest["run_id"], "protocol_sha256": manifest["protocol_sha256"],
                        "cases": len(protocol["case_ids"]), "run_manifest_sha256": digest(folder / "run_manifest.json"),
                        "terminal_set_sha256": hashed(hashes), "elapsed_s": sum(o.get("elapsed_s", 0) for o in manifest["operations"]),
                        "api_usage": summarize_log(folder / "openrouter_calls.jsonl")})
    if len(set(cases)) != len(cases):
        raise ValueError("Shards overlap")
    if expected_cases is not None and set(expected_cases) != set(cases):
        raise ValueError("Shards do not cover exactly the expected case list")
    split = reference["split"]
    truth = {t["case_id"]: t for t in load_truth(archive, split)}
    selected = [truth[c] for c in truth if c in set(cases)]
    if len(selected) != len(cases):
        raise ValueError("Some shard cases are absent from the split")
    summaries = []
    for method in reference["methods"]:
        for repetition in sorted({r["repetition"] for r in records if r["method"] == method}):
            rows = [r for r in records if r["method"] == method and r["repetition"] == repetition]
            metrics, scored = score_predictions(selected, rows)
            events = [r["simulated_ledger_event"] for r in rows if r.get("simulated_ledger_event")]
            labels = {e["event_id"]: truth[r["case_id"]]["diagnosis"] for r in rows if (e := r.get("simulated_ledger_event"))}
            metrics.update(method=method, repetition=repetition, split=split, origin=reference["origin"],
                           provider=reference.get("provider", {}).get("name"), purpose="development",
                           wrongful_ledger_loss=wrongful_loss(events, labels), unmeasured_ledger_cases=len(selected) - len(events))
            folder = output / method / f"rep_{repetition:03d}"
            write_json(folder / "metrics.json", metrics)
            write_jsonl(folder / "scored_cases.jsonl", scored)
            summaries.append({"method": method, "repetition": repetition, "macro_f1": metrics["macro_f1"],
                              **{k: metrics[k] for k in ("accuracy", "false_accusation_rate", "missed_detection_rate", "coverage",
                                                         "insufficient_evidence_rate", "failure_rate")},
                              "failure_reasons": metrics["failure_reasons"]})
    order = {case: index for index, case in enumerate(t["case_id"] for t in selected)}
    write_jsonl(output / "predictions.jsonl", sorted(records, key=lambda r: (order[r["case_id"]], r["repetition"], r["method"])))
    write_json(output / "summary.json", summaries)
    write_json(output / "merge_manifest.json", {
        "task": "T27", "created_at_utc": datetime.now(timezone.utc).isoformat(), "split": split, "cases": len(cases),
        "case_ids_sha256": hashed([t["case_id"] for t in selected]), "common_protocol": reference, "shards": sources,
        "expected_predictions": len(records), "archive_sha256": digest(archive),
        "scorer_sha256": digest(ROOT / "iov_diagnosis/scoring.py"), "tool_sha256": digest(Path(__file__)),
        "artifacts_sha256": {p.relative_to(output).as_posix(): digest(p) for p in sorted(output.rglob("*")) if p.is_file()}})
    return summaries


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shards", type=Path, nargs="+", required=True)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--expected-cases", type=Path, help="JSON array every shard case must come from, covered exactly")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        for row in merge(args.shards, args.archive, args.output_dir, read(args.expected_cases) if args.expected_cases else None):
            print(f"{row['method']} rep {row['repetition']}: macro-F1 {row['macro_f1']:.4f}, accuracy {row['accuracy']['numerator']}/{row['accuracy']['denominator']}, "
                  f"false accusations {row['false_accusation_rate']['numerator']}/{row['false_accusation_rate']['denominator']}, failures {row['failure_rate']['numerator']}")
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Merge failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
