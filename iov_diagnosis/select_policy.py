"""Declared validation selection of arbiter and witness-gate settings by deterministic replay (T25).

The settings selected here (the plan's `validation.tuned_keys`) affect only arbitration and the witness
gate. They never change a prompt, a correction, the debate trigger or any model request, so one completed
validation batch under the development candidate determines every candidate's decisions exactly. For
each candidate the saved final verified reports of every collaborative case are re-arbitrated with the
real arbiter and witness gate; triaged and failed cases keep their recorded outcome. Before selecting,
the replay must reproduce every recorded diagnosis under the run's own policy.

Selection follows the declaration in configs/experiment_plan_relay.json. Labels are read on the scoring
side only, after all predictions exist.
"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path

from .artifacts import write_json
from .data import DEFAULT_ARCHIVE, ROOT, TRAIN_SPLIT, VALIDATION_SPLIT, iter_cases
from .decision import arbitrate, witness_gate
from .scoring import load_truth, score_predictions

ALLOWED_SPLITS = (VALIDATION_SPLIT, TRAIN_SPLIT)  # relay_train only for development dry runs of this tool


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_traces(run_dir, method, repetition=0):
    manifest = read(run_dir / "run_manifest.json")
    if manifest.get("status") != "complete":
        raise ValueError("Selection needs a complete batch run")
    traces = {}
    for path in sorted((run_dir / "records").glob("*.json")):
        record = read(path)
        if record["method"] != method or record["repetition"] != repetition:
            continue
        trace_path = run_dir / "cases" / record["case_key"] / f"attempt_{record['attempt']:06d}" / "trace.json"
        if digest(trace_path) != record["trace_sha256"]:
            raise ValueError(f"Trace hash mismatch for {record['case_id']}")
        traces[record["case_id"]] = (record, read(trace_path))
    return manifest, traces


GATE_KEYS = ("allow_local_monitor", "gate_witness_shortfall", "gate_contradiction_shortfall", "monitor_min_rssi_dbm",
             "witness_fraction_spread", "gate_single_monitor_shortfall", "gate_single_monitor_max_queue_drop_claim",
             "gate_single_monitor_max_heading_change")


def replay(case, record, trace, policy, gates=None):
    if record["execution_status"] != "completed":
        return None
    decision = trace.get("decision") or {}
    if decision.get("triaged"):
        return "benign"
    if gates is None:
        gate = witness_gate(case, policy)
    else:
        key = (case.case_id, tuple(policy.get(k) for k in GATE_KEYS))
        if key not in gates:
            gates[key] = witness_gate(case, policy)
        gate = gates[key]
    return arbitrate(trace["verified_reports"], gate, policy)["diagnosis"]


def selection_key(row, preference):
    m = row["metrics"]
    key = [m["macro_f1"], -m["false_accusation_rate"]["value"], m["per_class"]["malicious"]["recall"]]
    for name, direction in preference:
        key.append(row["settings"][name] * (1 if direction == "higher" else -1))
    return tuple(key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=ALLOWED_SPLITS, default=VALIDATION_SPLIT)
    parser.add_argument("--plan", type=Path, default=ROOT / "configs/experiment_plan_relay.json")
    parser.add_argument("--base-policy", type=Path, required=True,
                        help="The exact policy file the run used; its hash must match the run protocol")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.output_dir.exists():
        raise SystemExit("Output directory must not exist")
    plan = read(args.plan)
    declaration = plan["validation"]["policy_selection"]
    method = declaration["method"]
    manifest, traces = load_traces(args.run_dir, method)
    protocol = manifest["protocol"]
    if protocol["split"] != args.split:
        raise SystemExit("Run split differs from the requested split")
    base_policy = deepcopy(next(iter(traces.values()))[1]["policy"])
    if any(t[1]["policy"] != base_policy for t in traces.values()):
        raise SystemExit("Traces disagree on the run policy")
    if digest(args.base_policy) != protocol["inputs_sha256"]["policy"] or read(args.base_policy) != base_policy:
        raise SystemExit("--base-policy is not the policy file this run used")
    cases = {c.case_id: c for c in iter_cases(args.archive, args.split) if c.case_id in traces}
    if set(cases) != set(protocol["case_ids"]) or set(traces) != set(protocol["case_ids"]):
        raise SystemExit("Run does not cover its declared cases")

    # 1. Replay consistency under the run's own policy.
    mismatches = [cid for cid, (record, trace) in traces.items()
                  if replay(cases[cid], record, trace, base_policy) != record["diagnosis"]]
    if mismatches:
        raise SystemExit(f"Replay does not reproduce {len(mismatches)} recorded diagnoses, e.g. {mismatches[:3]}")

    grid = declaration["grid"]
    keys = list(grid)
    if set(keys) != set(declaration["tuned_keys"]):
        raise SystemExit("Grid keys must equal the declared tuned keys")
    truth = load_truth(args.archive, args.split)
    truth = [t for t in truth if t["case_id"] in traces]
    rows, gates = [], {}
    for values in itertools.product(*(grid[k] for k in keys)):
        settings = dict(zip(keys, values))
        policy = {**base_policy, **settings}
        predictions = []
        for cid, (record, trace) in traces.items():
            diagnosis = replay(cases[cid], record, trace, policy, gates)
            predictions.append({"case_id": cid, "split": args.split, "diagnosis": diagnosis,
                                "execution_status": record["execution_status"]})
        metrics, _ = score_predictions(truth, predictions)
        rows.append({"settings": settings, "metrics": {k: metrics[k] for k in (
            "macro_f1", "per_class", "accuracy", "false_accusation_rate", "missed_detection_rate", "coverage",
            "insufficient_evidence_rate", "failure_rate", "quality_on_decided_cases", "confusion_matrix")}})

    cap = declaration["max_far"]
    feasible = [r for r in rows if r["metrics"]["false_accusation_rate"]["value"] is not None
                and r["metrics"]["false_accusation_rate"]["value"] <= cap]
    preference = [(p["key"], p["direction"]) for p in declaration["tie_break_preference"]]
    if feasible:
        selected, outcome = max(feasible, key=lambda r: selection_key(r, preference)), "cap_met"
    else:
        # Declared fallback: the lowest false-accusation rate, then the declared key order.
        selected = max(rows, key=lambda r: (-r["metrics"]["false_accusation_rate"]["value"], *selection_key(r, preference)))
        outcome = "cap_unmet_lowest_far_fallback"
    selected_policy = {**base_policy, **selected["settings"]}
    selected_policy.pop("note", None)

    args.output_dir.mkdir(parents=True)
    (args.output_dir / "base_policy.json").write_bytes(Path(args.base_policy).read_bytes())
    write_json(args.output_dir / "grid.json", rows)
    write_json(args.output_dir / "selected_policy.json", selected_policy)
    result = {
        "version": 1, "task": "T25", "purpose": "declared validation selection by deterministic replay",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "split": args.split, "method": method, "run_id": manifest["run_id"],
        "run_manifest_sha256": digest(args.run_dir / "run_manifest.json"),
        "run_protocol_sha256": manifest["protocol_sha256"],
        "plan_sha256": digest(args.plan), "declaration": declaration,
        "base_policy_file_sha256": digest(args.output_dir / "base_policy.json"),
        "base_policy_sha256": canonical(base_policy), "selected_policy_sha256": canonical(selected_policy),
        "selected_policy_file_sha256": digest(args.output_dir / "selected_policy.json"),
        "changed_keys": sorted(k for k in selected_policy if selected_policy[k] != base_policy.get(k)),
        "replay_consistency": {"cases": len(traces), "mismatches": 0},
        "candidates": len(rows), "feasible": len(feasible), "outcome": outcome,
        "selected": selected, "grid_sha256": digest(args.output_dir / "grid.json"),
        "tool_sha256": digest(Path(__file__)),
    }
    write_json(args.output_dir / "selection.json", result)
    print(json.dumps({"outcome": outcome, "selected": selected["settings"],
                      "macro_f1": selected["metrics"]["macro_f1"],
                      "far": selected["metrics"]["false_accusation_rate"]["value"],
                      "malicious_recall": selected["metrics"]["per_class"]["malicious"]["recall"]}, indent=1))


if __name__ == "__main__":
    main()
