"""Run the bounded T09 graph on one training case, with explicit mock/live mode."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import zipfile

from .artifacts import write_json
from .data import DEFAULT_ARCHIVE, DEFAULT_TRAIN_SPLIT, DEFAULT_POLICY, ROOT, load_case
from .decision import load_policy
from .diagnose import PROMPT, digest
from .ollama import ModelError, http_chat, strict_json, validate_config
from .specialists import ROLES
from .workflow import CORRECTION_PROMPT, DEBATE_PROMPT, run_workflow, validate_workflow


def scripted_transport(script, config):
    if not isinstance(script, dict) or not isinstance(script.get("origin"), str) or not isinstance(script.get("first"), dict) or set(script["first"]) != set(ROLES):
        raise ValueError("Mock script requires origin and exactly four first-round roles")
    for phase in ("correction", "debate"):
        if not isinstance(script.get(phase, {}), dict) or set(script.get(phase, {})) - set(ROLES):
            raise ValueError("Unknown mock phase role")

    def transport(config, request):
        data = json.loads(request["messages"][1]["content"])
        role = data["view"]["role"]
        phase = data["orchestration_context"]["phase"]
        entry = deepcopy(script.get(phase, {}).get(role, script["first"][role]))
        if not isinstance(entry, dict) or len(entry) != 1:
            raise ValueError("Mock entry must contain exactly one report, response or error")
        if "error" in entry:
            if entry["error"] not in ("timeout", "service_unavailable", "service_error", "model_unavailable"):
                raise ValueError("Unknown mock error")
            raise ModelError(entry["error"], "Synthetic transport failure")
        if "response" in entry:
            return entry["response"]
        if "report" not in entry:
            raise ValueError("Unknown mock entry")
        return {"model": config["model"], "done": True, "done_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(entry["report"], allow_nan=False)}}
    return transport


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=[DEFAULT_TRAIN_SPLIT], default=DEFAULT_TRAIN_SPLIT)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/diagnosis.json")
    parser.add_argument("--workflow", type=Path, default=ROOT / "configs/orchestration.json")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    mocks = parser.add_mutually_exclusive_group()
    mocks.add_argument("--mock-reports", type=Path, help="Controlled reports repeated in every phase; no model calls.")
    mocks.add_argument("--mock-script", type=Path, help="Synthetic per-phase response/failure script.")
    parser.add_argument("--environment", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = args.output_dir.resolve()
        inputs = [args.archive, args.config, args.workflow, args.policy, PROMPT, CORRECTION_PROMPT, DEBATE_PROMPT]
        inputs += [p for p in (args.mock_reports, args.mock_script, args.environment) if p]
        if any(p.resolve() == output or output in p.resolve().parents for p in inputs):
            raise ValueError("Output directory overlaps an input")
        if output.exists() and any(output.iterdir()):
            raise ValueError("Use a new/empty output directory to preserve attempts")
        config = validate_config(strict_json(args.config.read_text(encoding="utf-8-sig")))
        policy = load_policy(args.policy)
        workflow = strict_json(args.workflow.read_text(encoding="utf-8"))
        validate_workflow(workflow, policy)
        origin = "mock" if args.mock_reports or args.mock_script else "live"
        transport = http_chat
        if args.mock_script:
            transport = scripted_transport(strict_json(args.mock_script.read_text(encoding="utf-8")), config)
        elif args.mock_reports:
            fixture = strict_json(args.mock_reports.read_text(encoding="utf-8"))
            if not isinstance(fixture, dict) or not isinstance(fixture.get("origin"), str) or set(fixture.get("reports", {})) != set(ROLES):
                raise ValueError("Controlled fixture requires origin and four reports")
            transport = scripted_transport({"origin": fixture["origin"], "first": {
                role: {"report": report} for role, report in fixture["reports"].items()}}, config)
        case = load_case(args.archive, args.split, args.case_id)
        run_id = "T09-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        metadata = {"run_id": run_id, "task": "T09", "purpose": "mock integration" if origin == "mock" else "training collaborative smoke",
                    "recorded_at_utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
                    "command": [sys.executable, "-m", "iov_diagnosis.collaborate", *sys.argv[1:]],
                    "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                    "config_sha256": digest(args.config), "workflow_sha256": digest(args.workflow),
                    "policy_sha256": digest(args.policy), "archive_sha256": digest(args.archive),
                    "contract_sha256": digest(ROOT / "configs/evidence_contract.json"),
                    "prompt_sha256": {p.name: digest(p) for p in (PROMPT, CORRECTION_PROMPT, DEBATE_PROMPT)},
                    "environment_sha256": digest(args.environment) if args.environment else None,
                    "fixture_sha256": digest(args.mock_reports or args.mock_script) if args.mock_reports or args.mock_script else None,
                    "source_sha256": {name: digest(ROOT / "iov_diagnosis" / name) for name in
                                      ("workflow.py", "collaborate.py", "diagnose.py", "ollama.py", "decision.py", "ledger.py", "data.py", "evidence.py")}}

        def checkpoint(trace):
            write_json(output / "trace.json", {**trace, **metadata})
        result = run_workflow(case, config, policy, workflow, transport, origin, checkpoint)
        write_json(output / "prediction.json", {"case_id": case.case_id, "split": case.split, "run_id": run_id,
                   "origin": origin, "method": "collaborative", "execution_status": result["execution_status"],
                   "diagnosis": result["diagnosis"], "runtime_s": result["runtime_s"],
                   "agent_calls": result["agent_calls"], "tool_calls": result["tool_calls"],
                   "token_accounting": result["budget"], "decision": result["decision"],
                   "simulated_ledger_event": result["simulated_ledger_event"]})
        write_json(output / "reports.json", {"origin": origin + "_bounded_collaborative", "case_id": case.case_id,
                   "split": case.split, "execution_status": result["execution_status"], "reports": result["reports"]})
        write_json(output / "run_manifest.json", {**metadata, "origin": origin, "execution_status": result["execution_status"],
                   "expected_cases": 1, "completed_cases": int(result["execution_status"] == "completed"),
                   "failed_cases": int(result["execution_status"] != "completed"), "agent_calls": result["agent_calls"],
                   "tool_calls": result["tool_calls"], "runtime_s": result["runtime_s"],
                   "artifacts_sha256": {name: digest(output / name) for name in ("trace.json", "prediction.json", "reports.json")}})
        print(f"{origin}: {result['execution_status']}; diagnosis {result['diagnosis']}; calls {result['agent_calls']}; {output}")
        return 0 if result["execution_status"] == "completed" else 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Collaborative diagnosis failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
