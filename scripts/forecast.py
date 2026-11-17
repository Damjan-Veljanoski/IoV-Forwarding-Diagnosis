"""T12 compute forecast from a measured relay_train batch (development only).

Measured quantities come from one completed batch: wall time of the batch, per-method summed GPU-side
runtime and calls, and the share of windows closed at triage. Wall time is apportioned to methods by
their share of summed runtime. The forecast multiplies the per-window wall cost by planned cases x
repetitions per partition, scales by the expected non-triaged share, and adds a declared retry allowance.
"""

import argparse
import json
from pathlib import Path
import statistics


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--plan", type=Path, default=Path("configs/experiment_plan_relay.json"))
    parser.add_argument("--triage-share", type=float, required=True,
                        help="Share of windows closed at triage, measured on relay_train (scripts/train_analysis.py)")
    parser.add_argument("--allowance", type=float, default=0.15, help="Retry/reproduction allowance fraction")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = read(args.run_dir / "run_manifest.json")
    records = [read(p) for p in (args.run_dir / "records").glob("*.json")]
    by_method = {}
    for r in records:
        by_method.setdefault(r["method"], []).append(r)
    total_runtime = sum(r["runtime_s"] for r in records)
    if manifest.get("status") != "complete" or len(manifest.get("operations", [])) != 1:
        raise SystemExit("Pass a complete batch executed in one uninterrupted operation")
    wall = manifest["operations"][0].get("elapsed_s")
    if wall is None:
        raise SystemExit("Run manifest has no elapsed time")
    plan = read(args.plan)
    cases = {"relay_validation": 1322, "relay_test": 1370, "easy_test": 500, "hard_stress_test": 1000, "case_heldout_test": 500}
    reps = {"relay_validation": plan["validation"]["repetitions"], **plan["evaluation"]["repetitions_by_split"]}
    methods = {}
    for method, items in by_method.items():
        windows = len(items)
        nontriaged = [r for r in items if r["agent_calls"] > 0] or items
        share = sum(r["runtime_s"] for r in items) / total_runtime
        wall_per_window = wall * share / windows
        wall_per_nontriaged = wall * share / len(nontriaged)
        methods[method] = {"windows": windows, "nontriaged_windows": len(nontriaged),
                           "mean_runtime_s": statistics.mean(r["runtime_s"] for r in items),
                           "mean_calls": statistics.mean(r["agent_calls"] for r in items),
                           "wall_share": share, "wall_s_per_nontriaged_window": wall_per_nontriaged,
                           "wall_s_per_window_in_pilot": wall_per_window}
    forecast = {}
    for split, n in cases.items():
        hours = 0.
        for method, m in methods.items():
            # Triage closes windows without calls only in the workflow methods; B3 always makes its one call.
            triaged = args.triage_share if method in ("collaborative", "verifier_off") else 0.
            windows = n * reps[split] * (1 - triaged)
            hours += windows * m["wall_s_per_nontriaged_window"] / 3600
        forecast[split] = {"cases": n, "repetitions": reps[split], "gpu_hours": hours, "with_allowance": hours * (1 + args.allowance)}
    result = {"purpose": "T12 compute forecast from a relay_train pilot; not a result", "run_id": manifest["run_id"],
              "concurrency": manifest["protocol"]["concurrency"], "pilot_wall_s": wall, "triage_share": args.triage_share,
              "allowance": args.allowance, "methods": methods, "forecast": forecast,
              "total_gpu_hours_with_allowance": sum(f["with_allowance"] for f in forecast.values())}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "methods"}, indent=1))
    for method, m in methods.items():
        print(method, {k: round(v, 2) if isinstance(v, float) else v for k, v in m.items()})


if __name__ == "__main__":
    main()
