"""Reconcile every frozen shard and optionally score full-split predictions."""

import argparse
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json, write_jsonl
from iov_diagnosis.batch import expected_keys, hashed, read, validate_record
from iov_diagnosis.diagnose import digest
from scripts.prepare_protocol import fresh, inside, text_present, verify_preparation


def root_path(value):
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def merge(prepared, freeze_dir, receipt_path, output, score=False):
    output = fresh(output)
    prepared, freeze_dir = Path(prepared).resolve(), Path(freeze_dir).resolve()
    preparation = verify_preparation(prepared)
    frozen, receipt = read(freeze_dir / "freeze_manifest.json"), read(receipt_path)
    if (frozen["version"] != 2 or frozen["status"] != "frozen"
            or frozen["readiness"]["preparation_sha256"] != digest(prepared / "preparation.json")
            or frozen["readiness"]["execution_sha256"] != preparation["execution_sha256"]):
        raise ValueError("Freeze package differs from this preparation/execution plan")
    if receipt.get("version") != 1 or not text_present(receipt.get("operator")) or receipt.get("execution_sha256") != preparation["execution_sha256"]:
        raise ValueError("Execution receipt needs an operator and matching plan")
    groups = [g for g in preparation["groups"] if g["stage"] == "evaluation" and g["id"] == receipt["group_id"]]
    if len(groups) != 1 or groups[0] not in frozen["groups"]:
        raise ValueError("Group is not part of this frozen evaluation")
    group = groups[0]
    refs = receipt["runs"]
    if len(refs) != len(group["jobs"]) or {r["job_id"] for r in refs} != set(group["jobs"]):
        raise ValueError("Require exactly every shard, without missing/duplicate jobs")
    if len({root_path(r["run_dir"]).resolve() for r in refs}) != len(refs):
        raise ValueError("Shard run directories must be distinct")
    starts, records, sources = [], {}, {}
    for name in group["jobs"]:
        job = next(j for j in preparation["jobs"] if j["id"] == name)
        directory = root_path(next(r["run_dir"] for r in refs if r["job_id"] == name)).resolve()
        manifest = read(directory / "run_manifest.json")
        marker = freeze_dir / (name + ".json")
        if (digest(marker) != frozen["marker_sha256"].get(marker.name)
                or read(marker)["execution_sha256"] != preparation["execution_sha256"]
                or read(marker)["protocol_sha256"] != job["protocol_sha256"]
                or manifest["freeze_sha256"] != digest(marker)
                or manifest["protocol_sha256"] != job["protocol_sha256"]
                or manifest["protocol"] != read(prepared / job["protocol_file"])
                or manifest["status"] != "complete"):
            raise ValueError("Shard is incomplete or differs from its frozen protocol/marker")
        p = manifest["protocol"]
        expected = expected_keys(p["split"], p["case_ids"], p["methods"], p["repeats"])
        actual_files = {path.stem for path in (directory / "records").glob("*.json")}
        if actual_files != {key["case_key"] for key in expected}:
            raise ValueError("Shard has omitted or extra terminal records")
        hashes = {}
        for key in expected:
            path = directory / "records" / (key["case_key"] + ".json")
            row = read(path)
            validate_record(directory, row, key, manifest)
            if read(directory / "cases" / key["case_key"] / "attempt_000001/outcome.json") != row:
                raise ValueError("Shard outcome and terminal record disagree")
            if key["case_key"] in records:
                raise ValueError("Overlapping shard terminal key")
            records[key["case_key"]] = row
            hashes[key["case_key"]] = digest(path)
        if hashes != manifest["terminal_sha256"] or manifest["expected_predictions"] != len(expected) or manifest["terminal_predictions"] != len(expected):
            raise ValueError("Shard terminal accounting/hash mismatch")
        sources[name] = {"run_id": manifest["run_id"], "protocol_sha256": job["protocol_sha256"],
                         "run_manifest_sha256": digest(directory / "run_manifest.json"), "terminal_sha256": hashes}
        starts.append(datetime.fromisoformat(manifest["operations"][0]["at_utc"]))
    execution = receipt.get("execution")
    if group["group"] == "gpu":
        policy = read(prepared / "plan.json")["execution"]
        if (not execution or execution.get("status") != "complete" or execution.get("concurrency") != group["concurrency"]
                or execution.get("ollama_num_parallel") != policy["ollama_num_parallel"]
                or execution.get("server_state_policy") != policy["server_state_policy"]
                or execution.get("warmup") != policy["warmup"] or execution.get("warmup_requests") != 1):
            raise ValueError("Missing/mismatched GPU concurrency/server-state record")
        restart = datetime.fromisoformat(execution["restart_at_utc"])
        if restart.tzinfo is None or not datetime.fromisoformat(frozen["frozen_at_utc"]) <= restart <= min(starts):
            raise ValueError("Server restart must follow freeze and precede both shard invocations")
        if digest(root_path(execution["server_log"]["path"])) != execution["server_log"]["sha256"]:
            raise ValueError("Server log evidence hash mismatch")
    case_ids = read(prepared / f"cases/{group['split']}.json")
    if hashed(case_ids) != group["full_case_ids_sha256"]:
        raise ValueError("Full source case list differs")
    expected = expected_keys(group["split"], case_ids, group["methods"], group["repeats"])
    if set(records) != {key["case_key"] for key in expected}:
        raise ValueError("Shard union does not cover the complete supplied split")
    ordered = [records[key["case_key"]] for key in expected]
    metrics_by_group = {}
    if score:
        # Evaluation-only lazy imports; preparation and inference never load truth.
        from iov_diagnosis.scoring import load_truth, score_predictions
        from iov_diagnosis.ledger import wrongful_loss
        truth = {r["case_id"]: r for r in load_truth(root_path(preparation["archive"]), group["split"])}
        truth = [truth[c] for c in case_ids]
        truth_map = {r["case_id"]: r["diagnosis"] for r in truth}
        for method in group["methods"]:
            for rep in range(group["repeats"]):
                rows = [r for r in ordered if r["method"] == method and r["repetition"] == rep]
                metrics, scored = score_predictions(truth, rows)
                events = [r["simulated_ledger_event"] for r in rows if r.get("simulated_ledger_event")]
                event_truth = {r["simulated_ledger_event"]["event_id"]: truth_map[r["case_id"]] for r in rows if r.get("simulated_ledger_event")}
                metrics.update(method=method, repetition=rep, purpose="frozen full-split merged evaluation",
                               wrongful_ledger_loss=wrongful_loss(events, event_truth), unmeasured_ledger_cases=len(truth)-len(events))
                metrics_by_group[f"{method}/rep_{rep:03d}"] = (metrics, scored)
    output.mkdir(parents=True)
    write_jsonl(output / "predictions.jsonl", ordered)
    for name, (metrics, scored) in metrics_by_group.items():
        write_json(output / name / "metrics.json", metrics)
        write_jsonl(output / name / "scored_cases.jsonl", scored)
    result = {"version": 1, "status": "complete", "group_id": group["id"], "split": group["split"],
              "configuration_sha256": preparation["configuration_sha256"], "execution_sha256": preparation["execution_sha256"],
              "preparation_sha256": digest(prepared / "preparation.json"), "freeze_manifest_sha256": digest(freeze_dir / "freeze_manifest.json"),
              "execution_receipt_sha256": digest(receipt_path), "operator": receipt["operator"], "execution": execution,
              "sources": sources, "expected_predictions": len(expected), "terminal_predictions": len(ordered),
              "failed_predictions": sum(r["execution_status"] != "completed" for r in ordered),
              "scored": score, "note": "Global metrics use all cases together, never an average of shard F1. Server state is operator-recorded log-linked evidence, not remote attestation.",
              "tool_sha256": digest(Path(__file__)), "artifacts_sha256": {p.relative_to(output).as_posix(): digest(p) for p in output.rglob("*") if p.is_file()}}
    write_json(output / "merge_manifest.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--freeze-dir", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    try:
        result = merge(args.prepared, args.freeze_dir, args.receipt, args.output_dir, args.score)
        print(f"Reconciled {result['terminal_predictions']} terminals, {result['failed_predictions']} failures; scored={result['scored']}")
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Shard merge refused: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
