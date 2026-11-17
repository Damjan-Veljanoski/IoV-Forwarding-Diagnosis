"""Prepare ID-only run manifests; check readiness; freeze only completed evidence."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
import random
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json  # noqa: E402
from iov_diagnosis.data import DEFAULT_POLICY, DEFAULT_RF_DIR, DEFAULT_THRESHOLD  # noqa: E402
from iov_diagnosis.batch import CPU, METHODS, expected_keys, hashed, protocol_for, read, validate_record
from iov_diagnosis.data import SPLITS, check_study_archive
from iov_diagnosis.diagnose import digest


DEFAULTS = {
    "model": ROOT / "configs/diagnosis.json", "workflow": ROOT / "configs/orchestration.json",
    "policy": DEFAULT_POLICY,
    "threshold": DEFAULT_THRESHOLD,
    "rf": DEFAULT_RF_DIR,
    "environment": ROOT / "artifacts/setup/environment.json",
}
RELAY_ARCHIVE = ROOT / "artifacts/local/relay-data-v1/relay-split-v1.zip"
RELAY_AUDIT = ROOT / "artifacts/split_study/relay_split_v1/materialization_audit.json"
RELAY_PLAN = ROOT / "configs/experiment_plan_relay.json"
# Settings that act only in arbitration or the witness gate: they never change a prompt or model request.
REPLAY_TUNABLE = {"theta_high", "theta_benign", "kappa_min", "K_min", "monitor_min_rssi_dbm",
                  "gate_witness_shortfall", "gate_contradiction_shortfall"}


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
    if plan.get("version") != 1 or plan.get("status") != "development_candidate_not_frozen":
        raise ValueError("Unknown candidate plan")
    if plan["core_experiments"] != ["E1", "E4"] or plan["methods"] != {"cpu": list(CPU), "gpu": list(METHODS[2:])}:
        raise ValueError("Core methods must match the registered E1/E4 comparison")
    if plan["validation"]["split"] != "relay_validation" or plan["validation"]["repetitions"] != 1:
        raise ValueError("Validation must use one complete validation partition once")
    if plan.get("split_version") != "relay-split-v1":
        raise ValueError("Relay plan must declare split_version relay-split-v1")
    if plan["evaluation"]["splits"] != [s for s in SPLITS if s.endswith("test")]:
        raise ValueError("Keep the main and three challenge test partitions separate")
    repeats = plan["evaluation"]["llm_repetitions"]
    if type(repeats) is not int or not 3 <= repeats <= 100 or plan["evaluation"]["minimum_stochastic_repetitions"] != 3:
        raise ValueError("Evaluation requires at least three stochastic repetitions")
    per_split = plan["evaluation"].get("repetitions_by_split", {})
    if per_split:
        if set(per_split) != set(plan["evaluation"]["splits"]) or per_split["relay_test"] != repeats:
            raise ValueError("Per-split repetitions must cover all tests and match the main count")
        if any(type(n) is not int or not 1 <= n <= 100 for n in per_split.values()):
            raise ValueError("Invalid secondary repetitions")
    if plan["required_decisions"] != ["comparator_parity", "policy_and_witness_validation", "baseline_features_and_rf", "limits_and_repetitions"]:
        raise ValueError("Missing required configuration decisions")
    selection = plan["validation"].get("policy_selection")
    if selection is not None:
        tuned = selection.get("tuned_keys")
        if (not isinstance(tuned, list) or not tuned or not set(tuned) <= REPLAY_TUNABLE
                or set(selection.get("grid", {})) != set(tuned) or type(selection.get("max_far")) not in (int, float)
                or selection.get("method") != "collaborative"):
            raise ValueError("Validation policy selection must declare replay-tunable keys, their grid, a FAR cap and the method")


def partition_ids(archive, audit):
    """Read only top-level identity; never parse messages, telemetry or truth."""
    if (audit.get("status") != "passed" or audit.get("split_version") != "relay-split-v1"
            or audit.get("source_partitions_preserved") is not True or digest(archive) != audit["archive_sha256"]):
        raise ValueError("Archive does not match the passed relay-split-v1 materialization audit")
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
                        raise ValueError("Invalid sample_id in partition")
                    ids.append(case_id)
            if (len(ids) != count or spec["expected_rows"] != count or len(set(ids)) != count
                    or raw_hash.hexdigest() != spec["sha256"]
                    or hashlib.sha256("\n".join(ids).encode()).hexdigest() != spec["ordered_sample_ids_sha256"]):
                raise ValueError("Partition count/order/content differs from audit: " + split)
            result[split] = ids
    if len(set(c for ids in result.values() for c in ids)) != sum(map(len, result.values())):
        raise ValueError("Cross-partition sample identity overlap")
    return result


def sample_cases(ids, plan):
    """Declared seeded subsets of partition IDs (plan case_sampling). Uses identity order only, never labels or telemetry.

    A partition absent from case_sampling keeps every case. Sampled IDs keep their partition order."""
    sampling = plan.get("case_sampling")
    if sampling is None:
        return ids, {}
    seed, sizes = sampling.get("seed"), sampling.get("sizes", {})
    if type(seed) is not int or not isinstance(sizes, dict) or not sizes or set(sizes) - set(ids) or "relay_train" in sizes:
        raise ValueError("case_sampling needs an integer seed and sizes for known evaluation partitions")
    result, record = dict(ids), {}
    for split, size in sizes.items():
        if type(size) is not int or not 1 <= size <= len(ids[split]):
            raise ValueError("Invalid sample size for " + split)
        chosen = sorted(random.Random(f"{seed}:{split}").sample(range(len(ids[split])), size))
        result[split] = [ids[split][i] for i in chosen]
        record[split] = {"partition_cases": len(ids[split]), "sampled_cases": size, "seed": seed,
                         "rule": "random.Random(f'{seed}:{split}').sample(range(partition size), size), partition order kept"}
    return result, record


def protocol(archive, split, ids, methods, repeats, inputs):
    return protocol_for(archive, split, ids, methods, repeats, inputs["model"], inputs["workflow"],
                        inputs["policy"], inputs["threshold"], inputs["rf"], None,
                        inputs["environment"] if any(m not in CPU for m in methods) else None)


def prepare(folder, archive, audit_path=RELAY_AUDIT, plan_path=RELAY_PLAN, inputs=None):
    folder = fresh(folder)
    inputs = {k: Path(v).resolve() for k, v in (inputs or DEFAULTS).items()}
    archive = Path(archive).resolve()
    plan, audit = read(plan_path), read(audit_path)
    validate_plan(plan)
    check_study_archive(archive)
    ids, sampling = sample_cases(partition_ids(archive, audit), plan)
    # Fingerprinting protocols loads configuration, not inference models or cases.
    jobs = []
    for stage, splits in (("validation", [plan["validation"]["split"]]), ("evaluation", plan["evaluation"]["splits"])):
        for split in splits:
            for group, methods in plan["methods"].items():
                repeats = plan["validation"]["repetitions"] if stage == "validation" else plan["evaluation"].get("repetitions_by_split", {}).get(split, plan["evaluation"]["llm_repetitions"]) if group == "gpu" else 1
                p = protocol(archive, split, ids[split], methods, repeats, inputs)
                name = split + "_" + group
                jobs.append({"id": name, "stage": stage, "split": split, "group": group,
                             "methods": methods, "repeats": repeats, "cases": f"cases/{split}.json",
                             "protocol_file": f"protocols/{name}.json", "protocol_sha256": hashed(p),
                             "expected_predictions": len(expected_keys(split, ids[split], methods, repeats)),
                             "protocol": p})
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
        write_json(folder / job["protocol_file"], job.pop("protocol"))
    manifest = {"version": 1, "status": "prepared_not_frozen", "purpose": "T13 laptop preparation; ID metadata only, no predictions",
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "configuration_sha256": config_id, "archive": display(archive),
                "inputs": {k: display(v) for k, v in inputs.items()},
                "audit_sha256": digest(audit_path), "original_plan_sha256": digest(plan_path),
                "evaluation_sha256": evaluation,
                "tool_sha256": digest(Path(__file__)), "jobs": jobs,
                "case_counts": {k: len(v) for k, v in ids.items()}, "case_sampling": sampling,
                "files_sha256": {p.relative_to(folder).as_posix(): digest(p) for p in sorted(folder.rglob("*.json"))}}
    write_json(folder / "preparation.json", manifest)
    readiness = {"version": 1, "operator": None, "preparation_sha256": digest(folder / "preparation.json"),
                 "configuration_sha256": config_id,
                 "T10": {"status": "pending", "artifact": None, "sha256": None, "conclusion": None},
                 "T12": {"status": "pending", "artifact": None, "sha256": None, "conclusion": None,
                         "llm_repetitions": plan["evaluation"]["llm_repetitions"], "estimated_gpu_hours": None,
                         "available_gpu_hours": None, "concurrency": 1,
                         "pilot_cases_per_method": {m: 0 for m in plan["methods"]["gpu"]}},
                 "validation_runs": [],
                 "policy_selection_dir": None,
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
        commands[job["id"]] = {"requires": ["T10 acceptance", "T12 timing/forecast"] if job["stage"] == "validation" else ["published T13 freeze"], "argv": args}
    write_json(folder / "commands.json", commands)
    return manifest


def verify_preparation(folder):
    folder = Path(folder).resolve()
    manifest = read(folder / "preparation.json")
    if manifest["version"] != 1 or manifest["status"] != "prepared_not_frozen":
        raise ValueError("Not a preparation bundle")
    for path, expected in manifest["files_sha256"].items():
        if digest(inside(folder, path)) != expected:
            raise ValueError("Prepared file changed: " + path)
    validate_plan(read(folder / "plan.json"))
    for path, expected in manifest["evaluation_sha256"].items():
        if digest(ROOT / path) != expected:
            raise ValueError("Evaluation configuration changed: " + path)
    inputs = {k: Path(v) if Path(v).is_absolute() else ROOT / v for k, v in manifest["inputs"].items()}
    archive = Path(manifest["archive"])
    if not archive.is_absolute():
        archive = ROOT / archive
    for job in manifest["jobs"]:
        candidate = read(inside(folder, job["protocol_file"]))
        current = protocol(archive, job["split"], read(inside(folder, job["cases"])), job["methods"], job["repeats"], inputs)
        if candidate != current or hashed(current) != job["protocol_sha256"]:
            raise ValueError("Current source/config/runtime differs from prepared protocol: " + job["id"])
    expected_ids = {s + "_" + group for s in [read(folder / "plan.json")["validation"]["split"], *read(folder / "plan.json")["evaluation"]["splits"]] for group in ("cpu", "gpu")}
    if len(manifest["jobs"]) != 10 or {j["id"] for j in manifest["jobs"]} != expected_ids:
        raise ValueError("Prepared job matrix is incomplete")
    validation_split = read(folder / "plan.json")["validation"]["split"]
    cpu = read(folder / f"protocols/{validation_split}_cpu.json")
    gpu = read(folder / f"protocols/{validation_split}_gpu.json")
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


def policy_selection_binding(folder, job, run, planned, selection_dir):
    """Accept a GPU validation run made under the pre-selection policy only through a declared, hash-bound selection.

    The run protocol must equal the prepared protocol except for the policy file hash. The selection must name this
    exact run, start from the exact policy file the run used, end at the exact policy file the prepared configuration
    uses, follow the plan's declaration, and change only the declared tuned keys (which never alter model requests)."""
    if selection_dir is None:
        raise ValueError("Validation batch is incomplete, mock, or a different candidate")
    selection_dir = Path(selection_dir).resolve()
    selection = read(selection_dir / "selection.json")
    plan = read(folder / "plan.json")
    declaration = plan["validation"]["policy_selection"]
    other = deepcopy(run["protocol"]); other["inputs_sha256"].pop("policy")
    expected = deepcopy(planned); expected["inputs_sha256"].pop("policy")
    base_file, selected_file = selection_dir / "base_policy.json", selection_dir / "selected_policy.json"
    base, selected = read(base_file), read(selected_file)
    tuned = set(declaration["tuned_keys"])
    if (job["group"] != "gpu" or other != expected
            or selection.get("run_manifest_sha256") != digest(Path(run["_dir"]) / "run_manifest.json")
            or selection.get("run_protocol_sha256") != run["protocol_sha256"] or selection.get("run_id") != run["run_id"]
            or selection.get("declaration") != declaration or selection.get("split") != planned["split"]
            or digest(base_file) != run["protocol"]["inputs_sha256"]["policy"]
            or digest(base_file) != selection.get("base_policy_file_sha256")
            or digest(selected_file) != selection.get("selected_policy_file_sha256")
            or digest(selected_file) != planned["inputs_sha256"]["policy"]
            or digest(selection_dir / "grid.json") != selection.get("grid_sha256")
            or selection.get("replay_consistency", {}).get("mismatches") != 0
            or {k for k in set(base) | set(selected) if base.get(k) != selected.get(k)} - tuned):
        raise ValueError("Validation run and policy selection do not bind to this prepared configuration")
    return {"selection_sha256": digest(selection_dir / "selection.json"), "selected_policy_sha256": digest(selected_file)}


def validation_evidence(folder, manifest, runs, selection_dir=None):
    expected_jobs = {j["id"]: j for j in manifest["jobs"] if j["stage"] == "validation"}
    if not isinstance(runs, list) or len(runs) != 2 or {r["job_id"] for r in runs} != set(expected_jobs):
        raise ValueError("Both complete CPU and GPU validation batches are required")
    references = {}
    for ref in runs:
        job = expected_jobs[ref["job_id"]]
        run_dir = Path(ref["run_dir"]).resolve()
        run = read(run_dir / "run_manifest.json")
        planned = read(inside(folder, job["protocol_file"]))
        selection = None
        if run["status"] != "complete":
            raise ValueError("Validation batch is incomplete, mock, or a different candidate")
        if run["protocol"] != planned or run["protocol_sha256"] != job["protocol_sha256"]:
            selection = policy_selection_binding(folder, job, {**run, "_dir": str(run_dir)}, planned, selection_dir)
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
        if (scored["protocol_sha256"] != run["protocol_sha256"] or scored["run_id"] != run["run_id"]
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
                    or metrics["protocol_sha256"] != run["protocol_sha256"] or metrics["run_id"] != run["run_id"]
                    or metrics["method"] != method or metrics["repetition"] != 0):
                raise ValueError("Validation metrics omit cases or use a mock/test run")
        references[job["id"]] = {"run_manifest_sha256": digest(run_dir / "run_manifest.json"), "score_manifest_sha256": digest(scores / "score_manifest.json")}
        if selection:
            references[job["id"]]["policy_selection"] = selection
    return references


def readiness(folder, receipt_path):
    folder = Path(folder).resolve()
    manifest = verify_preparation(folder)
    receipt = read(receipt_path)
    problems, evidence = [], {}
    if receipt.get("version") != 1 or receipt.get("preparation_sha256") != digest(folder / "preparation.json") or receipt.get("configuration_sha256") != manifest["configuration_sha256"]:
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
                or numbers[0] > numbers[1] or budget["llm_repetitions"] != plan["evaluation"]["llm_repetitions"]
                or type(budget["concurrency"]) is not int or budget["concurrency"] < 1
                or any(type(budget["pilot_cases_per_method"][m]) is not int or budget["pilot_cases_per_method"][m] < 10 for m in METHODS[2:])):
            raise ValueError("Need a feasible forecast for these repetitions and at least ten pilot cases per LLM method")
    except (ValueError, KeyError, TypeError) as error:
        problems.append("T12 budget: " + str(error))
    for key in plan["required_decisions"]:
        entry = receipt.get("decisions", {}).get(key, {})
        if entry.get("status") != "resolved" or not text_present(entry.get("rationale")):
            problems.append("Configuration decision pending: " + key)
    try:
        evidence["validation"] = validation_evidence(folder, manifest, receipt.get("validation_runs"), receipt.get("policy_selection_dir"))
    except (OSError, ValueError, KeyError, TypeError) as error:
        problems.append("Validation: " + str(error))
    return {"version": 1, "status": "ready" if not problems else "pending", "problems": problems,
            "preparation_sha256": digest(folder / "preparation.json"), "readiness_sha256": digest(receipt_path),
            "configuration_sha256": manifest["configuration_sha256"], "evidence": evidence}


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
                  "configuration_sha256": manifest["configuration_sha256"], "preparation_sha256": report["preparation_sha256"],
                  "readiness_sha256": report["readiness_sha256"]}
        write_json(output / (job["id"] + ".json"), marker)
        jobs.append(job)
    write_json(output / "freeze_manifest.json", {"version": 1, "status": "frozen",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(), "readiness": report, "jobs": jobs,
        "marker_sha256": {p.name: digest(p) for p in output.glob("*.json")}})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--archive", type=Path, default=RELAY_ARCHIVE)
    prep.add_argument("--audit", type=Path, default=RELAY_AUDIT)
    prep.add_argument("--plan", type=Path, default=RELAY_PLAN)
    prep.add_argument("--output-dir", type=Path, required=True)
    for name in DEFAULTS:
        prep.add_argument("--" + name, type=Path, help="Defaults are the relay-split-v1 study inputs")
    for action in ("check", "freeze"):
        p = sub.add_parser(action)
        p.add_argument("--prepared", type=Path, required=True)
        p.add_argument("--readiness", type=Path, required=True)
        if action == "freeze":
            p.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            inputs = {k: getattr(args, k) or DEFAULTS[k] for k in DEFAULTS}
            result = prepare(args.output_dir, args.archive, args.audit, args.plan, inputs)
            print(f"Prepared {len(result['jobs'])} candidate jobs; NOT FROZEN. Configuration {result['configuration_sha256']}")
        elif args.action == "check":
            result = readiness(args.prepared, args.readiness)
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "ready" else 2
        else:
            freeze(args.prepared, args.readiness, args.output_dir)
            print("Frozen eight evaluation protocols; no inference executed")
        return 0
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        print("Protocol preparation failed: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
