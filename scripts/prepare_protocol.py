"""Prepare ID-only run manifests; check readiness; freeze only completed evidence."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import CPU, METHODS, expected_keys, hashed, protocol_for, read, validate_record
from iov_diagnosis.data import SPLITS
from iov_diagnosis.diagnose import digest


DEFAULTS = {
    "model": ROOT / "configs/diagnosis.json", "workflow": ROOT / "configs/orchestration.json",
    "policy": ROOT / "configs/decision_policy.json",
    "threshold": ROOT / "artifacts/baseline/validation/threshold_config.json",
    "rf": ROOT / "artifacts/random_forest/regularization",
    "environment": ROOT / "artifacts/setup/gpu-pc-inference.json",
}


def display(path):
    path = Path(path).resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)


def inside(folder, relative):
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError("Bundle path escapes its directory")
    return path


def fresh(folder):
    folder = Path(folder).resolve()
    if folder.exists():
        raise ValueError("Destination must not exist; preserve previous preparations/freezes")
    return folder


def validate_plan(plan):
    if plan.get("version") != 2 or plan.get("status") != "development_candidate_not_frozen":
        raise ValueError("Unknown candidate plan")
    if plan["core_experiments"] != ["E1", "E4"] or plan["methods"] != {"cpu": list(CPU), "gpu": list(METHODS[2:])}:
        raise ValueError("Core methods must match the registered E1/E4 comparison")
    if plan["validation"]["split"] != "medium_validation" or plan["validation"]["repetitions"] != 1:
        raise ValueError("Validation must use the complete medium_validation partition once")
    if plan["evaluation"]["splits"] != [s for s in SPLITS if s.endswith("test") or s == "hard_stress_test"]:
        raise ValueError("Keep all four supplied test partitions separate")
    evaluation = plan["evaluation"]
    if evaluation["main_split"] != "medium_test" or evaluation["minimum_main_repetitions"] != 3:
        raise ValueError("Main stochastic comparisons require at least three repetitions")
    if set(evaluation["repetitions_by_split"]) != set(evaluation["splits"]) or set(evaluation["gpu_methods_by_split"]) != set(evaluation["splits"]):
        raise ValueError("Every supplied test split needs explicit methods/repetitions")
    for split in evaluation["splits"]:
        repeats = evaluation["repetitions_by_split"][split]
        methods = evaluation["gpu_methods_by_split"][split]
        if type(repeats) is not int or not (3 if split == "medium_test" else 1) <= repeats <= 100:
            raise ValueError("Invalid main/secondary repetition count")
        if methods != list(METHODS[2:] if split == "medium_test" else METHODS[2:4]):
            raise ValueError("Keep main E1/E4 and separate secondary E1 comparisons")
    execution = plan["execution"]
    if (execution["validation_concurrency"] != 1 or execution["evaluation_gpu_concurrency"] != 2
            or execution["evaluation_gpu_shards"] != 2 or execution["ollama_num_parallel"] != 2
            or execution["shard_rule"] != "contiguous_source_order_halves"
            or execution["server_state_policy"] != "fresh_server_per_group_fixed_warmup"
            or execution["warmup"] != {"prompt": "Reply OK.", "num_predict": 4, "think": False, "temperature": 0, "seed": 42}):
        raise ValueError("Unsupported or incomplete concurrency/server-state contract")
    if any(type(plan["budget"][key]) not in (int, float) or not math.isfinite(plan["budget"][key]) or plan["budget"][key] < 0
           for key in ("allowance_fraction", "fixed_overhead_hours")):
        raise ValueError("Invalid forecast allowance")
    if plan["required_decisions"] != ["b3_guidance_fairness", "policy_and_witness_validation", "retained_features_and_rf", "limits_and_repetitions"]:
        raise ValueError("Missing required configuration decisions")


def partition_ids(archive, audit):
    """Read only top-level identity; never parse messages, telemetry or truth."""
    if audit.get("status") != "passed" or audit.get("partitions_preserved") is not True or digest(archive) != audit["archive_sha256"]:
        raise ValueError("Archive does not match the passed supplied-partition audit")
    result = {}
    with zipfile.ZipFile(archive) as source:
        for split, count in SPLITS.items():
            spec = audit["splits"][split]
            raw_hash, ids = hashlib.sha256(), []
            with source.open(spec["member"]) as rows:
                for line in rows:
                    raw_hash.update(line)
                    case_id = json.loads(line).get("sample_id")
                    if not isinstance(case_id, str) or not case_id or "\n" in case_id or "\r" in case_id:
                        raise ValueError("Invalid sample_id in supplied partition")
                    ids.append(case_id)
            if (len(ids) != count or spec["expected_rows"] != count or len(set(ids)) != count
                    or raw_hash.hexdigest() != spec["sha256"]
                    or hashlib.sha256("\n".join(ids).encode()).hexdigest() != spec["ordered_sample_ids_sha256"]):
                raise ValueError("Partition count/order/content differs from audit: " + split)
            result[split] = ids
    if len(set(c for ids in result.values() for c in ids)) != sum(map(len, result.values())):
        raise ValueError("Cross-partition sample identity overlap")
    return result


def protocol(archive, split, ids, methods, repeats, inputs):
    return protocol_for(archive, split, ids, methods, repeats, inputs["model"], inputs["workflow"],
                        inputs["policy"], inputs["threshold"], inputs["rf"], None,
                        inputs["environment"] if any(m not in CPU for m in methods) else None)


def job_specs(plan, ids):
    jobs, groups = [], []
    for stage, splits in (("validation", ["medium_validation"]), ("evaluation", plan["evaluation"]["splits"])):
        for split in splits:
            for group, registered in plan["methods"].items():
                parallel = stage == "evaluation" and group == "gpu"
                group_id = split + "_" + group
                methods = plan["evaluation"]["gpu_methods_by_split"][split] if parallel else registered
                repeats = plan["evaluation"]["repetitions_by_split"][split] if parallel else 1
                shards = 2 if parallel else 1
                group_jobs = []
                for shard in range(shards):
                    name = group_id + (f"_shard_{shard:03d}" if shards > 1 else "")
                    start, end = (len(ids[split])*shard//shards, len(ids[split])*(shard+1)//shards)
                    selected = ids[split][start:end]
                    if not selected:
                        raise ValueError("Cannot produce an empty shard")
                    jobs.append({"id": name, "stage": stage, "split": split, "group": group,
                                 "group_id": group_id, "shard_index": shard, "shards": shards,
                                 "concurrency": shards, "methods": methods, "repeats": repeats,
                                 "cases": f"cases/shards/{name}.json" if shards > 1 else f"cases/{split}.json",
                                 "protocol_file": f"protocols/{name}.json",
                                 "expected_predictions": len(expected_keys(split, selected, methods, repeats)),
                                 "case_ids": selected})
                    group_jobs.append(name)
                groups.append({"id": group_id, "stage": stage, "split": split, "group": group,
                               "concurrency": shards, "jobs": group_jobs, "methods": methods, "repeats": repeats,
                               "full_case_ids_sha256": hashed(ids[split]), "full_case_count": len(ids[split]),
                               "server_state_policy": plan["execution"]["server_state_policy"] if group == "gpu" else "not_applicable"})
    return jobs, groups


def forecast(plan, jobs):
    path = Path(plan["budget"]["timing_artifact"])
    if not path.is_absolute():
        path = ROOT / path
    data = read(path)["t12"]
    if data["status"].split(";", 1)[0].strip() != "accepted":
        raise ValueError("Forecast requires accepted timing evidence")
    speedup = data["concurrency_measurement"]["speedup_used"]
    if type(speedup) not in (int, float) or not math.isfinite(speedup) or not 1 <= speedup <= 2:
        raise ValueError("Invalid measured two-worker speedup")
    mean, proxy, by_group = 0., 0., {}
    for job in jobs:
        if job["stage"] != "evaluation" or job["group"] != "gpu":
            continue
        timing = [data["timing_s"][m] for m in job["methods"]]
        if any(t["n"] < 10 or not all(type(t[k]) in (int, float) and math.isfinite(t[k]) and t[k] > 0 for k in ("mean_s", "p90_s")) for t in timing):
            raise ValueError("Need measured timings from at least ten cases per LLM method")
        units = len(job["case_ids"]) * job["repeats"]
        seconds = units * sum(t["mean_s"] for t in timing) / speedup
        p90 = units * sum(t["p90_s"] for t in timing) / speedup
        mean += seconds; proxy += p90
        by_group[job["group_id"]] = by_group.get(job["group_id"], 0.) + seconds / 3600
    allowance, overhead = plan["budget"]["allowance_fraction"], plan["budget"]["fixed_overhead_hours"]
    return {"version": 1, "purpose": "Pilot-based forecast, not measured final runtime or a feasibility guarantee",
            "timing_artifact": display(path), "timing_sha256": digest(path), "speedup_used": speedup,
            "group_mean_hours": by_group, "evaluation_mean_hours": mean/3600,
            "evaluation_p90_sum_proxy_hours": proxy/3600,
            "allowance_fraction": allowance, "fixed_overhead_hours": overhead,
            "planned_gpu_hours": mean/3600*(1+allowance)+overhead,
            "p90_sum_proxy_with_allowance_hours": proxy/3600*(1+allowance)+overhead,
            "limits": "Small training pilot; method p90 sums are a planning proxy, not a confidence bound. Completed validation excluded; actual available hours must be refreshed at freeze."}


def execution_identity(plan, groups):
    return hashed({"plan": plan, "groups": groups,
                   "merge_tool_sha256": digest(ROOT / "scripts/merge_protocol_runs.py")})


def prepare(folder, archive, audit_path=ROOT / "artifacts/data/dataset_manifest.json",
            plan_path=ROOT / "configs/experiment_plan.json", inputs=None):
    folder = fresh(folder)
    inputs = {k: Path(v).resolve() for k, v in (inputs or DEFAULTS).items()}
    archive = Path(archive).resolve()
    plan, audit = read(plan_path), read(audit_path)
    validate_plan(plan)
    ids = partition_ids(archive, audit)
    # Fingerprinting protocols loads configuration, not inference models or cases.
    jobs, groups = job_specs(plan, ids)
    budget = forecast(plan, jobs)
    for job in jobs:
        job["protocol"] = protocol(archive, job["split"], job["case_ids"], job["methods"], job["repeats"], inputs)
        job["protocol_sha256"] = hashed(job["protocol"])
    configuration = deepcopy({k: v for k, v in jobs[1]["protocol"].items() if k not in ("split", "case_ids", "methods", "repeats", "origin")})
    configuration["inputs_sha256"].update({k: v for k, v in jobs[0]["protocol"]["inputs_sha256"].items() if k in ("threshold", "rf_config", "rf_model")})
    evaluation = {"configs/label_mapping.json": digest(ROOT / "configs/label_mapping.json")}
    configuration["evaluation_sha256"] = evaluation
    config_id = hashed(configuration)
    folder.mkdir(parents=True)
    write_json(folder / "plan.json", plan)
    for split, values in ids.items():
        write_json(folder / f"cases/{split}.json", values)
    for job in jobs:
        write_json(folder / job["cases"], job.pop("case_ids"))
        write_json(folder / job["protocol_file"], job.pop("protocol"))
    write_json(folder / "groups.json", groups)
    write_json(folder / "forecast.json", budget)
    write_json(folder / "execution_schedule.json", {
        "version": 1, "max_gpu_processes": 2,
        "gpu_group_order": [g["id"] for g in groups if g["stage"] == "evaluation" and g["group"] == "gpu"],
        "instructions": plan["execution"]["instructions"], "execution": plan["execution"],
        "note": "Run both shard commands in each GPU group together. CPU groups can run independently. This file does not start or configure the server."})
    execution_id = execution_identity(plan, groups)
    manifest = {"version": 2, "status": "prepared_not_frozen", "purpose": "T13 laptop preparation; ID metadata only, no predictions",
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "configuration_sha256": config_id, "execution_sha256": execution_id, "archive": display(archive),
                "inputs": {k: display(v) for k, v in inputs.items()},
                "audit_sha256": digest(audit_path), "original_plan_sha256": digest(plan_path),
                "evaluation_sha256": evaluation,
                "tool_sha256": digest(Path(__file__)), "merge_tool_sha256": digest(ROOT / "scripts/merge_protocol_runs.py"),
                "jobs": jobs, "groups": groups,
                "case_counts": {k: len(v) for k, v in ids.items()},
                "files_sha256": {p.relative_to(folder).as_posix(): digest(p) for p in sorted(folder.rglob("*.json"))}}
    write_json(folder / "preparation.json", manifest)
    readiness = {"version": 2, "operator": None, "preparation_sha256": digest(folder / "preparation.json"),
                 "configuration_sha256": config_id, "execution_sha256": execution_id,
                 "T10": {"status": "pending", "artifact": None, "sha256": None, "conclusion": None},
                 "T12": {"status": "pending", "artifact": None, "sha256": None, "conclusion": None,
                         "repetitions_by_split": plan["evaluation"]["repetitions_by_split"], "estimated_gpu_hours": budget["planned_gpu_hours"],
                         "available_gpu_hours": None, "concurrency": plan["execution"]["evaluation_gpu_concurrency"],
                         "server_state_policy": plan["execution"]["server_state_policy"],
                         "pilot_cases_per_method": {m: 0 for m in plan["methods"]["gpu"]}},
                 "validation_runs": [],
                 "decisions": {k: {"status": "pending", "rationale": None} for k in plan["required_decisions"]}}
    write_json(folder / "readiness.template.json", readiness)
    commands = {}
    for job in jobs:
        args = [".venv/Scripts/python.exe", "-m", "iov_diagnosis.batch", "--archive", display(archive), "--split", job["split"],
                "--cases", display(folder / job["cases"]), "--methods", *job["methods"], "--repeats", str(job["repeats"])]
        for flag, key in (("model-config", "model"), ("workflow-config", "workflow"), ("policy-config", "policy"),
                          ("threshold-config", "threshold"), ("rf-dir", "rf")):
            args += ["--" + flag, display(inputs[key])]
        if job["group"] == "gpu":
            args += ["--environment", display(inputs["environment"])]
        if job["stage"] == "evaluation":
            args += ["--freeze", "<PUBLISHED_FREEZE_DIR>/" + job["id"] + ".json"]
        args += ["--output-dir", "artifacts/local/T13-runs/" + job["id"]]
        commands[job["id"]] = {"group_id": job["group_id"], "concurrency": job["concurrency"],
                               "requires": ["T10 acceptance", "T12 timing/forecast"] if job["stage"] == "validation" else ["published T13 freeze", "group server-state contract"], "argv": args}
    write_json(folder / "commands.json", commands)
    for group in groups:
        if group["stage"] != "evaluation":
            continue
        write_json(folder / ("receipts/" + group["id"] + ".template.json"), {
            "version": 1, "operator": None, "group_id": group["id"], "execution_sha256": execution_id,
            "runs": [{"job_id": name, "run_dir": "artifacts/local/T13-runs/" + name} for name in group["jobs"]],
            "execution": {"status": "pending", "concurrency": group["concurrency"],
                          "server_state_policy": group["server_state_policy"], "ollama_num_parallel": 2,
                          "restart_at_utc": None, "warmup": plan["execution"]["warmup"], "warmup_requests": 1,
                          "server_log": {"path": None, "sha256": None}} if group["group"] == "gpu" else None})
    return manifest


def verify_preparation(folder):
    folder = Path(folder).resolve()
    manifest = read(folder / "preparation.json")
    if manifest["version"] != 2 or manifest["status"] != "prepared_not_frozen":
        raise ValueError("Not a preparation bundle")
    for path, expected in manifest["files_sha256"].items():
        if digest(inside(folder, path)) != expected:
            raise ValueError("Prepared file changed: " + path)
    plan = read(folder / "plan.json")
    validate_plan(plan)
    for path, expected in manifest["evaluation_sha256"].items():
        if digest(ROOT / path) != expected:
            raise ValueError("Evaluation configuration changed: " + path)
    inputs = {k: Path(v) if Path(v).is_absolute() else ROOT / v for k, v in manifest["inputs"].items()}
    archive = Path(manifest["archive"])
    if not archive.is_absolute():
        archive = ROOT / archive
    ids = {split: read(folder / f"cases/{split}.json") for split in SPLITS}
    expected_jobs, groups = job_specs(plan, ids)
    if len(manifest["jobs"]) != len(expected_jobs) or manifest["groups"] != groups or read(folder / "groups.json") != groups:
        raise ValueError("Prepared job/group matrix is incomplete")
    if (manifest["execution_sha256"] != execution_identity(plan, groups)
            or manifest["merge_tool_sha256"] != digest(ROOT / "scripts/merge_protocol_runs.py")):
        raise ValueError("Execution contract changed")
    for job, expected in zip(manifest["jobs"], expected_jobs):
        case_ids = expected.pop("case_ids")
        if job != {**expected, "protocol_sha256": job["protocol_sha256"]} or read(inside(folder, job["cases"])) != case_ids:
            raise ValueError("Shard union/order or prepared job differs from plan")
        candidate = read(inside(folder, job["protocol_file"]))
        current = protocol(archive, job["split"], read(inside(folder, job["cases"])), job["methods"], job["repeats"], inputs)
        if candidate != current or hashed(current) != job["protocol_sha256"]:
            raise ValueError("Current source/config/runtime differs from prepared protocol: " + job["id"])
    if read(folder / "forecast.json") != forecast(plan, job_specs(plan, ids)[0]):
        raise ValueError("Pilot timing evidence or forecast changed")
    cpu = read(folder / "protocols/medium_validation_cpu.json")
    gpu = read(folder / "protocols/medium_validation_gpu.json")
    configuration = deepcopy({k: v for k, v in gpu.items() if k not in ("split", "case_ids", "methods", "repeats", "origin")})
    configuration["inputs_sha256"].update({k: v for k, v in cpu["inputs_sha256"].items() if k in ("threshold", "rf_config", "rf_model")})
    configuration["evaluation_sha256"] = manifest["evaluation_sha256"]
    if hashed(configuration) != manifest["configuration_sha256"]:
        raise ValueError("Prepared configuration identity changed")
    if manifest["tool_sha256"] != digest(Path(__file__)):
        raise ValueError("Preparation tool changed; create a new bundle")
    return manifest


def text_present(value):
    return isinstance(value, str) and bool(value.strip())


def evidence_ref(entry):
    if entry.get("status") != "passed" or not text_present(entry.get("conclusion")):
        raise ValueError("Passed evidence and a substantive conclusion are required")
    path = Path(entry["artifact"])
    if not path.is_absolute():
        path = ROOT / path
    if digest(path) != entry["sha256"]:
        raise ValueError("Evidence artifact hash mismatch")
    if not isinstance(read(path), dict):
        raise ValueError("Evidence must be a saved JSON object")


def validation_evidence(folder, manifest, runs):
    expected_jobs = {j["id"]: j for j in manifest["jobs"] if j["stage"] == "validation"}
    if not isinstance(runs, list) or len(runs) != 2 or {r["job_id"] for r in runs} != set(expected_jobs):
        raise ValueError("Both complete CPU and GPU validation batches are required")
    references = {}
    for ref in runs:
        job = expected_jobs[ref["job_id"]]
        run_dir = Path(ref["run_dir"]).resolve()
        run = read(run_dir / "run_manifest.json")
        planned = read(inside(folder, job["protocol_file"]))
        if run["protocol"] != planned or run["protocol_sha256"] != job["protocol_sha256"] or run["status"] != "complete":
            raise ValueError("Validation batch is incomplete, mock, or a different candidate")
        keys = expected_keys(planned["split"], planned["case_ids"], planned["methods"], planned["repeats"])
        hashes = {}
        for key in keys:
            path = run_dir / "records" / (key["case_key"] + ".json")
            validate_record(run_dir, read(path), key, run)
            hashes[key["case_key"]] = digest(path)
        if hashes != run["terminal_sha256"] or run["expected_predictions"] != len(keys):
            raise ValueError("Validation terminal accounting mismatch")
        scores = inside(run_dir, ref["score_directory"])
        scored = read(scores / "score_manifest.json")
        if (scored["protocol_sha256"] != job["protocol_sha256"] or scored["run_id"] != run["run_id"]
                or scored["terminal_sha256"] != hashes or scored["source_record_set_sha256"] != hashed(hashes)
                or scored["batch_status"] != "complete" or scored["expected_predictions"] != len(keys)
                or scored["available_predictions"] != len(keys)
                or scored["archive_sha256"] != planned["inputs_sha256"]["archive"]
                or scored["scorer_sha256"] != digest(ROOT / "iov_diagnosis/scoring.py")):
            raise ValueError("Validation scores are stale/incomplete")
        scored_files = {path.replace("\\", "/"): sha for path, sha in scored["artifacts_sha256"].items()}
        for path, expected in scored_files.items():
            if digest(inside(scores, path)) != expected:
                raise ValueError("Validation score artifact hash mismatch")
        for method in planned["methods"]:
            name = method + "/rep_000/metrics.json"
            if name not in scored_files:
                raise ValueError("Validation metrics are not bound to the score manifest")
            metrics = read(scores / name)
            if (metrics["purpose"] != "development" or metrics["total_cases"] != len(planned["case_ids"])
                    or metrics["protocol_sha256"] != job["protocol_sha256"] or metrics["run_id"] != run["run_id"]
                    or metrics["method"] != method or metrics["repetition"] != 0):
                raise ValueError("Validation metrics omit cases or use a mock/test run")
        references[job["id"]] = {"run_manifest_sha256": digest(run_dir / "run_manifest.json"), "score_manifest_sha256": digest(scores / "score_manifest.json")}
    return references


def readiness(folder, receipt_path):
    folder = Path(folder).resolve()
    manifest = verify_preparation(folder)
    receipt = read(receipt_path)
    problems, evidence = [], {}
    if (receipt.get("version") != 2 or receipt.get("preparation_sha256") != digest(folder / "preparation.json")
            or receipt.get("configuration_sha256") != manifest["configuration_sha256"] or receipt.get("execution_sha256") != manifest["execution_sha256"]):
        raise ValueError("Readiness receipt belongs to a different preparation/configuration")
    if not text_present(receipt.get("operator")):
        problems.append("Readiness operator is required")
    for task in ("T10", "T12"):
        try:
            evidence_ref(receipt[task])
            evidence[task] = receipt[task]["sha256"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(task + ": " + str(error))
    budget, plan = receipt["T12"], read(folder / "plan.json")
    try:
        numbers = [budget[k] for k in ("estimated_gpu_hours", "available_gpu_hours")]
        if (any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in numbers)
                or numbers[0] > numbers[1] or numbers[0] < read(folder / "forecast.json")["planned_gpu_hours"]
                or budget["repetitions_by_split"] != plan["evaluation"]["repetitions_by_split"]
                or type(budget["concurrency"]) is not int or budget["concurrency"] != plan["execution"]["evaluation_gpu_concurrency"]
                or budget["server_state_policy"] != plan["execution"]["server_state_policy"]
                or any(type(budget["pilot_cases_per_method"][m]) is not int or budget["pilot_cases_per_method"][m] < 10 for m in METHODS[2:])):
            raise ValueError("Need a feasible forecast for these repetitions and at least ten pilot cases per LLM method")
    except (ValueError, KeyError, TypeError) as error:
        problems.append("T12 budget: " + str(error))
    for key in plan["required_decisions"]:
        entry = receipt.get("decisions", {}).get(key, {})
        if entry.get("status") != "resolved" or not text_present(entry.get("rationale")):
            problems.append("Configuration decision pending: " + key)
    try:
        evidence["validation"] = validation_evidence(folder, manifest, receipt.get("validation_runs"))
    except (OSError, ValueError, KeyError, TypeError) as error:
        problems.append("Validation: " + str(error))
    return {"version": 1, "status": "ready" if not problems else "pending", "problems": problems,
            "preparation_sha256": digest(folder / "preparation.json"), "readiness_sha256": digest(receipt_path),
            "configuration_sha256": manifest["configuration_sha256"], "execution_sha256": manifest["execution_sha256"], "evidence": evidence}


def freeze(folder, receipt_path, output):
    output = fresh(output)
    report = readiness(folder, receipt_path)
    if report["status"] != "ready":
        raise ValueError("Freeze refused: " + "; ".join(report["problems"]))
    manifest = verify_preparation(folder)
    output.mkdir(parents=True)
    jobs = []
    for job in manifest["jobs"]:
        if job["stage"] != "evaluation":
            continue
        marker = {"version": 1, "status": "frozen", "protocol_sha256": job["protocol_sha256"],
                  "job_id": job["id"], "group_id": job["group_id"], "execution_sha256": manifest["execution_sha256"],
                  "configuration_sha256": manifest["configuration_sha256"], "preparation_sha256": report["preparation_sha256"],
                  "readiness_sha256": report["readiness_sha256"]}
        write_json(output / (job["id"] + ".json"), marker)
        jobs.append(job)
    write_json(output / "freeze_manifest.json", {"version": 2, "status": "frozen",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(), "readiness": report, "jobs": jobs,
        "groups": [g for g in manifest["groups"] if g["stage"] == "evaluation"],
        "execution": read(Path(folder) / "plan.json")["execution"],
        "marker_sha256": {p.name: digest(p) for p in output.glob("*.json")}})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    prep.add_argument("--audit", type=Path, default=ROOT / "artifacts/data/dataset_manifest.json")
    prep.add_argument("--plan", type=Path, default=ROOT / "configs/experiment_plan.json")
    prep.add_argument("--output-dir", type=Path, required=True)
    for name, default in DEFAULTS.items():
        prep.add_argument("--" + name, type=Path, default=default)
    for action in ("check", "freeze"):
        p = sub.add_parser(action)
        p.add_argument("--prepared", type=Path, required=True)
        p.add_argument("--readiness", type=Path, required=True)
        if action == "freeze":
            p.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            result = prepare(args.output_dir, args.archive, args.audit, args.plan, {k: getattr(args, k) for k in DEFAULTS})
            print(f"Prepared {len(result['jobs'])} candidate jobs; NOT FROZEN. Configuration {result['configuration_sha256']}")
        elif args.action == "check":
            result = readiness(args.prepared, args.readiness)
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "ready" else 2
        else:
            freeze(args.prepared, args.readiness, args.output_dir)
            print("Frozen evaluation shard protocols; no inference executed")
        return 0
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        print("Protocol preparation failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
