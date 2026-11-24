"""Run one medium_train case through OpenRouter with the unchanged iov_diagnosis runners.

Sends that case's permitted observations to OpenRouter and the pinned provider.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import platform
import subprocess
import sys
import zipfile

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.data import ROOT, load_case
from iov_diagnosis.decision import load_policy
from iov_diagnosis.diagnose import digest, run_case
from iov_diagnosis.evidence import EVIDENCE_TOOLS
from iov_diagnosis.ollama import ModelError, strict_json
from iov_diagnosis.single import run_single
from iov_diagnosis.specialists import ROLES, run_specialists, validate_workflow as validate_first_round
from iov_diagnosis.workflow import run_workflow, validate_workflow

from .check import require_ready
from .transport import OpenRouterTransport, load_key, summarize_log, validate_routing

MODES = ("specialist", "specialists", "collaborate", "single")
LOG = "openrouter_calls.jsonl"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--split", choices=["medium_train"], default="medium_train")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--role", choices=EVIDENCE_TOOLS, default="congestion", help="specialist mode only")
    parser.add_argument("--verifier-off", action="store_true", help="collaborate mode only")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/openrouter_diagnosis.json")
    parser.add_argument("--routing", type=Path, default=ROOT / "configs/openrouter_routing.json")
    parser.add_argument("--policy", type=Path, default=ROOT / "configs/decision_policy.json")
    parser.add_argument("--workflow", type=Path, help="Default: specialists.json for specialists, orchestration.json for collaborate/single.")
    parser.add_argument("--environment", type=Path, required=True, help="Passed iov_openrouter.check record.")
    parser.add_argument("--allow-data-egress", action="store_true",
                        help="Confirm this case's observations may be sent to OpenRouter and the pinned provider.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        mode = args.mode
        if (args.verifier_off and mode != "collaborate") or (mode == "specialist" and args.workflow):
            raise ValueError("--verifier-off applies to collaborate; specialist takes no workflow")
        workflow_path = args.workflow or ROOT / ("configs/specialists.json" if mode == "specialists" else "configs/orchestration.json")
        output = args.output_dir.resolve()
        inputs = [args.archive, args.config, args.routing, args.policy, args.environment, *sorted((ROOT / "prompts").glob("*.txt"))]
        inputs += [workflow_path] if mode != "specialist" else []
        if any(p.resolve() == output or output in p.resolve().parents for p in inputs):
            raise ValueError("Output directory overlaps an input")
        if output.exists() and any(output.iterdir()):
            raise ValueError("Use a new/empty output directory; previous attempts are retained")
        config = strict_json(args.config.read_text(encoding="utf-8-sig"))
        routing = validate_routing(strict_json(args.routing.read_text(encoding="utf-8-sig")), config)
        policy = load_policy(args.policy)
        workflow = None
        if mode != "specialist":
            workflow = strict_json(workflow_path.read_text(encoding="utf-8"))
            validate_first_round(workflow) if mode == "specialists" else validate_workflow(workflow, policy)
        require_ready(strict_json(args.environment.read_text(encoding="utf-8-sig")), args.config, args.routing, config, routing)
        if not args.allow_data_egress:
            raise ValueError("This sends the case's observations to OpenRouter and the pinned provider; "
                             "pass --allow-data-egress once that is permitted for the course data")
        key = load_key(routing["api_key_env"])
        case = load_case(args.archive, args.split, args.case_id)
        transport = OpenRouterTransport(config, routing, output / LOG, key)
        method = {"specialist": "single_specialist", "specialists": "four_specialist_first_round", "single": "single_agent",
                  "collaborate": "verifier_off" if args.verifier_off else "collaborative"}[mode]
        run_id = "T27-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        provenance = {"run_id": run_id, "task": "T27", "provider": "openrouter", "method": method,
                      "endpoint": routing["routing"]["order"][0], "purpose": "training API smoke",
                      "recorded_at_utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
                      "command": [sys.executable, "-m", "iov_openrouter.run", *argv],
                      "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                      "config_sha256": digest(args.config), "routing_sha256": digest(args.routing),
                      "policy_sha256": digest(args.policy), "workflow_sha256": digest(workflow_path) if workflow else None,
                      "archive_sha256": digest(args.archive), "contract_sha256": digest(ROOT / "configs/evidence_contract.json"),
                      "prompt_sha256": {p.name: digest(p) for p in sorted((ROOT / "prompts").glob("*.txt"))},
                      "environment_sha256": digest(args.environment), "fixture_sha256": None,
                      "source_sha256": {f"{package}/{p.name}": digest(p) for package in ("iov_diagnosis", "iov_openrouter")
                                        for p in sorted((ROOT / package).glob("*.py"))}}

        def checkpoint(trace):
            write_json(output / "trace.json", {**trace, **provenance})
        if mode == "specialist":
            result = run_case(case, args.role, config, policy, transport, "live", checkpoint)
        elif mode == "specialists":
            result = run_specialists(case, config, policy, workflow, transport, "live", checkpoint)
        elif mode == "collaborate":
            result = run_workflow(case, config, policy, workflow, transport, "live", checkpoint, verifier_enabled=not args.verifier_off)
        else:
            result = run_single(case, config, policy, workflow, transport, "live", checkpoint)
        checkpoint(result)
        status = result["execution_status"]
        identity = {"case_id": case.case_id, "split": case.split, "execution_status": status}
        files = ["trace.json"]
        if mode in ("collaborate", "single"):
            write_json(output / "prediction.json", {**identity, "run_id": run_id, "origin": "live", "method": method,
                       "diagnosis": result["diagnosis"], "runtime_s": result["runtime_s"], "agent_calls": result["agent_calls"],
                       "tool_calls": result["tool_calls"], "token_accounting": result["budget"], "decision": result.get("decision"),
                       "simulated_ledger_event": result["simulated_ledger_event"]})
            files.append("prediction.json")
        if mode != "single":
            reports = ({args.role: result["report"]} if result["report"] else {}) if mode == "specialist" else result["reports"]
            origin = {"specialist": "live_single_specialist", "specialists": "live_four_specialist_first_round",
                      "collaborate": "live_bounded_collaborative"}[mode]
            write_json(output / "reports.json", {"origin": origin, **identity, "reports": reports})
            files.append("reports.json")
        if mode == "specialists":
            for role, trace in result["roles"].items():
                write_json(output / "roles" / f"{role}.json", {**trace, **provenance})
            files += [f"roles/{role}.json" for role in ROLES if role in result["roles"]]
        log = output / LOG
        write_json(output / "run_manifest.json", {**provenance, "origin": "live", "execution_status": status, "expected_cases": 1,
                   "completed_cases": int(status == "completed"), "failed_cases": int(status != "completed"),
                   "agent_calls": result["agent_calls"], "tool_calls": result["tool_calls"], "runtime_s": result["runtime_s"],
                   "api_usage": summarize_log(log), "call_log_sha256": digest(log) if log.is_file() else None,
                   "artifacts_sha256": {name: digest(output / name) for name in files}})
        print(f"live openrouter {method}: {status}; calls {result['agent_calls']}; {output}")
        return 0 if status == "completed" else 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ModelError) as error:
        print(f"OpenRouter run failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
