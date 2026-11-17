"""Summarise the declared parallelism benchmark (artifacts/dev/parallel_bench/declaration.json).

Reads one complete relay_train run per OLLAMA_NUM_PARALLEL setting (artifacts/local/runs/parallel_bench_p<N>) and
its setup record (ollama ps, nvidia-smi), applies the declared decision rule and writes report.json.
"""

import argparse
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load(run_dir, cases):
    manifest = read(run_dir / "run_manifest.json")
    if manifest["status"] != "complete" or manifest["protocol"]["split"] != "relay_train" or manifest["protocol"]["case_ids"] != cases:
        raise SystemExit(f"{run_dir} is not a complete relay_train run on the declared cases")
    records = {}
    for path in (run_dir / "records").glob("*.json"):
        r = read(path)
        trace = read(run_dir / "cases" / r["case_key"] / f"attempt_{r['attempt']:06d}" / "trace.json")
        records[(r["method"], r["case_id"])] = (r, trace)
    return manifest, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--declaration", type=Path, default=ROOT / "artifacts/dev/parallel_bench/declaration.json")
    parser.add_argument("--runs", type=Path, default=ROOT / "artifacts/local")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/parallel_bench/report.json")
    args = parser.parse_args()
    declaration = read(args.declaration)
    cases = read(ROOT / declaration["cases"].split(":")[0])
    settings, results, runs = declaration["settings"], {}, {}
    for n in settings:
        manifest, records = load(args.runs / "runs" / f"parallel_bench_p{n}", cases)
        if manifest["protocol"]["concurrency"] != n:
            raise SystemExit(f"setting {n}: batch concurrency is {manifest['protocol']['concurrency']}")
        setup = (args.runs / f"parallel_bench_p{n}.setup.txt").read_text(encoding="utf-8")
        runs[n] = records
        rows = [r for r, _ in records.values()]
        deadline = [r.get("effective_runtime_s", r["runtime_s"]) for r in rows]
        results[n] = {"run_id": manifest["run_id"], "wall_s": manifest["operations"][-1]["elapsed_s"],
                      "operations": len(manifest["operations"]), "predictions": len(rows),
                      "failures": sum(r["execution_status"] != "completed" for r in rows),
                      "mean_runtime_s": statistics.mean(r["runtime_s"] for r in rows),
                      "max_case_runtime_s": max(deadline),
                      "prompt_tokens": sum(r["prompt_tokens"] or 0 for r in rows),
                      "completion_tokens": sum(r["completion_tokens"] or 0 for r in rows),
                      "full_gpu": "100% GPU" in setup, "setup_record": setup}
    ref = settings[0]
    for n in settings:
        same = [runs[n][k][0]["diagnosis"] == runs[ref][k][0]["diagnosis"] for k in runs[ref]]
        support = [(runs[n][k][1].get("decision") or {}).get("cause_support") == (runs[ref][k][1].get("decision") or {}).get("cause_support")
                   for k in runs[ref] if k[0] != "single_agent"]
        results[n]["diagnoses_identical_to_%d" % ref] = f"{sum(same)}/{len(same)}"
        results[n]["cause_support_identical_to_%d" % ref] = f"{sum(support)}/{len(support)}"
    base = results[4]["wall_s"]
    qualifies = {n: r["failures"] == 0 and r["full_gpu"] and r["max_case_runtime_s"] < 240 and r["wall_s"] <= 0.9 * base
                 for n, r in results.items() if n != 4}
    winners = sorted((n for n, ok in qualifies.items() if ok), key=lambda n: results[n]["wall_s"])
    if winners:
        best = winners[0]
        close = [n for n in winners if results[n]["wall_s"] <= 1.05 * results[best]["wall_s"]]
        decision = min(close)
    else:
        decision = 4
    report = {"declaration": declaration, "results": {str(n): r for n, r in results.items()},
              "speed_vs_4": {str(n): results[n]["wall_s"] / base for n in settings},
              "qualifies": {str(n): ok for n, ok in qualifies.items()}, "decision_num_parallel": decision}
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for n in settings:
        r = results[n]
        print(f"P{n}: wall {r['wall_s']:.0f}s ({r['wall_s'] / base:.2f}x of 4) fail {r['failures']} mean {r['mean_runtime_s']:.1f}s "
              f"max {r['max_case_runtime_s']:.0f}s gpu {r['full_gpu']} diag-same {r['diagnoses_identical_to_%d' % ref]} "
              f"support-same {r['cause_support_identical_to_%d' % ref]}")
    print("decision: OLLAMA_NUM_PARALLEL =", decision)


if __name__ == "__main__":
    main()
