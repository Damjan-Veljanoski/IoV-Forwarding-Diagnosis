"""T07 first-round four-specialist dispatch; no peer context or final verdict."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import time
import zipfile

from .artifacts import write_json
from .data import DEFAULT_ARCHIVE, DEFAULT_TRAIN_SPLIT, DEFAULT_POLICY, ROOT, load_case
from .decision import load_policy
from .diagnose import PROMPT, digest, run_case
from .evidence import CAUSE_BY_ROLE
from .ollama import http_chat, strict_json, validate_config

ROLES = tuple(CAUSE_BY_ROLE)


def validate_workflow(config):
    if not isinstance(config, dict) or set(config) != {"version", "role_order", "max_model_calls", "rounds", "retries", "status"}:
        raise ValueError("Unknown or incomplete first-round configuration")
    if type(config["version"]) is not int or config["version"] != 1 or config["role_order"] != list(ROLES):
        raise ValueError("First round requires each of the four assigned roles exactly once in canonical order")
    for key, expected in (("max_model_calls", 4), ("rounds", 1), ("retries", 0)):
        if type(config[key]) is not int or config[key] != expected:
            raise ValueError("T07 permits four calls, one round and no retries")
    if not isinstance(config["status"], str):
        raise ValueError("Workflow status must be a string")
    return config


def mock_transport(reports):
    """Synthetic reports never consult evidence or labels to manufacture a verdict."""
    if not isinstance(reports, dict) or set(reports) != set(ROLES):
        raise ValueError("Mock fixture must supply exactly four role-keyed reports")

    def transport(config, request):
        role = request["format"]["properties"]["agent"]["const"]
        return {"model": config["model"], "done": True, "done_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(reports[role], allow_nan=False)}}
    return transport


def run_specialists(case, model_config, policy, workflow, transport=http_chat, origin="live", event_sink=None):
    validate_config(model_config)
    validate_workflow(workflow)
    if origin not in ("mock", "live"):
        raise ValueError("Unknown transport origin")
    started = time.perf_counter()
    result = {"trace_version": 1, "stage": "four_specialist_first_round", "origin": origin,
              "case_id": case.case_id, "split": case.split, "source_line": case.line_number,
              "execution_status": "running", "workflow": deepcopy(workflow), "roles": {}, "reports": {},
              "verified_reports": {}, "role_failures": {}, "correction_requested": [],
              "agent_calls": 0, "tool_calls": 0, "final_relay_verdict": None,
              "events": [], "limits": {"max_model_calls": 4, "rounds": 1, "retries": 0},
              "limitations": ["first round only; no peer evidence or score sharing",
                              "T09 adds correction, debate, case-wide wall-time/token budgets and final arbitration"]}

    def save(event):
        result["agent_calls"] = sum(trace["agent_calls"] for trace in result["roles"].values())
        result["tool_calls"] = sum(trace["tool_calls"] for trace in result["roles"].values())
        result["events"].append(event)
        result["runtime_s"] = time.perf_counter() - started
        if event_sink:
            event_sink(result)

    save({"action": "start", "role_order": workflow["role_order"]})
    for role in workflow["role_order"]:
        # Persist every inner checkpoint; a crash cannot erase preceding roles.
        def checkpoint(trace, role=role):
            result["roles"][role] = deepcopy(trace)
            save({"action": "role_checkpoint", "role": role, "status": trace["execution_status"],
                  "inner_event": trace["events"][-1]["action"]})
        # The original case is never mutated; every tool builds its own view.
        trace = run_case(case, role, model_config, policy, transport, origin, checkpoint)
        result["roles"][role] = trace
        if trace["execution_status"] != "completed":
            result["role_failures"][role] = trace["execution_status"]
        else:
            result["reports"][role] = trace["report"]
            result["verified_reports"][role] = trace["verification"]
            if trace["verification"]["requery"]:
                result["correction_requested"].append(role)
        save({"action": "role_complete", "role": role, "status": trace["execution_status"]})
    assert result["agent_calls"] <= workflow["max_model_calls"]
    for field in ("prompt_tokens", "completion_tokens"):
        values = [trace[field] for trace in result["roles"].values() if trace["agent_calls"]]
        result[field] = sum(values) if values and all(value is not None for value in values) else None
        result[field + "_known_subtotal"] = sum(value for value in values if value is not None)
        result[field + "_unmeasured_calls"] = sum(value is None for value in values)
    failures = len(result["role_failures"])
    result["execution_status"] = ("invalid_input" if case.status == "invalid_input" else
                                  "failed" if failures == 4 else "partial_failure" if failures else "completed")
    save({"action": "first_round_complete", "status": result["execution_status"], "valid_reports": len(result["reports"])})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=[DEFAULT_TRAIN_SPLIT], default=DEFAULT_TRAIN_SPLIT)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/diagnosis.json")
    parser.add_argument("--workflow", type=Path, default=ROOT / "configs/specialists.json")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--mock-reports", type=Path, help="Explicit synthetic four-report fixture; no network access.")
    parser.add_argument("--environment", type=Path, help="Optional T02 record linked by hash, never sent to inference.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = args.output_dir.resolve()
        inputs = [args.archive, args.config, args.workflow, args.policy, PROMPT]
        inputs += [path for path in (args.mock_reports, args.environment) if path]
        if any(path.resolve() == output or output in path.resolve().parents for path in inputs):
            raise ValueError("Output directory overlaps an input")
        if output.exists() and any(output.iterdir()):
            raise ValueError("Use a new/empty output directory to retain prior attempts")
        config = validate_config(strict_json(args.config.read_text(encoding="utf-8-sig")))
        workflow = validate_workflow(strict_json(args.workflow.read_text(encoding="utf-8")))
        policy = load_policy(args.policy)
        origin = "mock" if args.mock_reports else "live"
        if args.mock_reports:
            fixture = strict_json(args.mock_reports.read_text(encoding="utf-8"))
            if not isinstance(fixture, dict) or not isinstance(fixture.get("origin"), str):
                raise ValueError("Mock fixture requires origin and reports")
            transport = mock_transport(fixture.get("reports"))
        else:
            transport = http_chat
        case = load_case(args.archive, args.split, args.case_id)
        run_id = "T07-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        provenance = {"run_id": run_id, "task": "T07", "purpose": "mock integration" if origin == "mock" else "training first-round smoke",
                      "recorded_at_utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
                      "command": [sys.executable, "-m", "iov_diagnosis.specialists", *sys.argv[1:]],
                      "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                      "config_sha256": digest(args.config), "workflow_sha256": digest(args.workflow),
                      "policy_sha256": digest(args.policy), "prompt_sha256": digest(PROMPT),
                      "contract_sha256": digest(ROOT / "configs/evidence_contract.json"), "archive_sha256": digest(args.archive),
                      "environment_sha256": digest(args.environment) if args.environment else None,
                      "fixture_sha256": digest(args.mock_reports) if args.mock_reports else None,
                      "source_sha256": {name: digest(ROOT / "iov_diagnosis" / name) for name in
                                        ("specialists.py", "diagnose.py", "ollama.py", "decision.py", "data.py", "evidence.py")}}

        def checkpoint(trace):
            write_json(output / "trace.json", {**trace, **provenance})
        result = run_specialists(case, config, policy, workflow, transport, origin, checkpoint)
        for role, trace in result["roles"].items():
            write_json(output / "roles" / f"{role}.json", {**trace, **provenance})
        write_json(output / "reports.json", {"origin": origin + "_four_specialist_first_round",
                   "case_id": case.case_id, "split": case.split, "execution_status": result["execution_status"],
                   "reports": result["reports"]})
        paths = ["trace.json", "reports.json", *[f"roles/{role}.json" for role in ROLES]]
        write_json(output / "run_manifest.json", {**provenance, "origin": origin,
                   "execution_status": result["execution_status"], "expected_cases": 1, "expected_roles": 4,
                   "valid_reports": len(result["reports"]), "failed_roles": len(result["role_failures"]),
                   "agent_calls": result["agent_calls"], "tool_calls": result["tool_calls"], "runtime_s": result["runtime_s"],
                   "artifacts_sha256": {name: digest(output / name) for name in paths}})
        print(f"{origin}: {result['execution_status']}; {len(result['reports'])}/4 reports; trace {output / 'trace.json'}")
        return 0 if result["execution_status"] == "completed" else 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Specialist dispatch failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
