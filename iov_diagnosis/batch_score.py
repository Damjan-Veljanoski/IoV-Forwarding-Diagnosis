"""Evaluation-only rescoring of a matched batch; never imported by inference."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
import zipfile

from .artifacts import write_json, write_jsonl
from .batch import expected_keys, read, validate_record, writer_lock, hashed
from .data import DEFAULT_ARCHIVE, DEVELOPMENT_SPLITS, ROOT
from .diagnose import digest
from .ledger import wrongful_loss
from .scoring import load_truth, score_predictions


def score_batch(folder, archive):
    folder = Path(folder).resolve()
    with writer_lock(folder):
        manifest = read(folder / "run_manifest.json")
        protocol = manifest["protocol"]
        if digest(archive) != protocol["inputs_sha256"]["archive"]:
            raise ValueError("Scoring archive differs from inference archive")
        expected = expected_keys(protocol["split"], protocol["case_ids"], protocol["methods"], protocol["repeats"])
        truth = {r["case_id"]: r for r in load_truth(archive, protocol["split"])}
        selected_truth = [truth[c] for c in protocol["case_ids"]]
        predictions, record_hashes = [], {}
        for entry in expected:
            path = folder / "records" / (entry["case_key"] + ".json")
            if path.exists():
                record = read(path); validate_record(folder, record, entry, manifest)
                sha = digest(path)
                if manifest["terminal_sha256"].get(entry["case_key"]) != sha:
                    raise ValueError("Uncommitted/tampered terminal record; resume/reconcile before scoring")
                record_hashes[entry["case_key"]] = sha
                predictions.append(record)
        if set(manifest["terminal_sha256"]) != set(record_hashes):
            raise ValueError("Missing terminal record; scoring would hide a committed result")
        destination = folder / "scores" / ("score_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        summaries = []
        groups = list(dict.fromkeys((e["method"], e["repetition"]) for e in expected))
        for method, repetition in groups:
            rows = [p for p in predictions if p["method"] == method and p["repetition"] == repetition]
            metrics, scored = score_predictions(selected_truth, rows)
            events = [r["simulated_ledger_event"] for r in rows if r.get("simulated_ledger_event")]
            truth_events = {r["simulated_ledger_event"]["event_id"]: truth[r["case_id"]]["diagnosis"] for r in rows if r.get("simulated_ledger_event")}
            metrics.update(run_id=manifest["run_id"], method=method, repetition=repetition,
                           protocol_sha256=manifest["protocol_sha256"], batch_status=manifest["status"],
                           purpose="mock integration; not model performance" if protocol["origin"] == "mock" else "development" if protocol["split"] in DEVELOPMENT_SPLITS else "frozen evaluation",
                           wrongful_ledger_loss=wrongful_loss(events, truth_events),
                           unmeasured_ledger_cases=len(selected_truth)-len(events))
            output = destination / method / f"rep_{repetition:03d}"
            write_json(output / "metrics.json", metrics)
            write_jsonl(output / "scored_cases.jsonl", scored)
            summaries.append({"method": method, "repetition": repetition, "macro_f1": metrics["macro_f1"],
                              "accuracy": metrics["accuracy"], "failure_rate": metrics["failure_rate"],
                              "false_accusation_rate": metrics["false_accusation_rate"]})
        write_json(destination / "summary.json", summaries)
        write_json(destination / "score_manifest.json", {"run_id": manifest["run_id"], "protocol_sha256": manifest["protocol_sha256"],
                   "source_record_set_sha256": hashed(record_hashes), "terminal_sha256": record_hashes,
                   "expected_predictions": len(expected), "available_predictions": len(predictions),
                   "batch_status": manifest["status"], "archive_sha256": digest(archive),
                   "scorer_sha256": digest(ROOT / "iov_diagnosis/scoring.py"),
                   "artifacts_sha256": {str(p.relative_to(destination)): digest(p) for p in destination.rglob("*") if p.is_file()}})
        write_json(folder / "scores/latest.json", {"directory": str(destination.relative_to(folder))})
        return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    args = parser.parse_args()
    try:
        print(f"Scored batch: {score_batch(args.run_dir, args.archive)}")
        return 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Batch scoring failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
