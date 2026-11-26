"""T05: one specialist smoke report with explicit mock/live transport and durable trace."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import time
import zipfile

from .artifacts import write_json
from .data import DEFAULT_ARCHIVE, DEFAULT_TRAIN_SPLIT, DEFAULT_POLICY, ROOT, load_case
from .decision import AgentReport, citation_index, citation_rules, eligible_citations, load_policy, rule_checks, verify_report
from .evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS
from .ollama import ModelError, http_chat, response_content, strict_json, validate_config

PROMPT = ROOT / "prompts/specialist.txt"
SCOPES = {
    "link": "Assess weak radio links or limited overhearing using measured versus reported RSSI.",
    "congestion": "Assess whether claimed queue occupancy/drops are consistent with observed forwarding delay.",
    "mobility": "Assess whether advertised motion and observed route changes plausibly explain loss; no standalone mobility truth label exists.",
    "witness": "Assess malicious forwarding plausibility from observed local/neighbor shortfalls and corroboration limits, not a final accusation."
}


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _git_revision():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "release-archive"


def build_request(view, role, config, policy=None):
    if role not in CAUSE_BY_ROLE or view["role"] != role:
        raise ValueError("Dispatched role/view mismatch")
    prompt = PROMPT.read_text(encoding="utf-8")
    policy = policy if policy is not None else load_policy()
    # Citation rules are rendered from the same policy the verifier applies.
    rules = citation_rules(role, policy)
    for key, value in (("ROLE", role), ("CAUSE", CAUSE_BY_ROLE[role]), ("SCOPE", SCOPES[role]), ("RULES", rules)):
        prompt = prompt.replace("$" + key, value)
    schema = AgentReport.model_json_schema()
    schema["properties"]["agent"] = {"type": "string", "const": role}
    schema["properties"]["cause"] = {"type": "string", "const": CAUSE_BY_ROLE[role]}
    schema["properties"]["coverage"] = {"type": "number", "const": view["coverage"]["fraction"]}
    # Constrain citations to this role's references that carry a direction rule. Stance and value stay the model's.
    eligible = eligible_citations(view, role, policy)
    citation = schema["$defs"]["Citation"]["properties"]
    citation["supports"] = {"type": "string", "const": CAUSE_BY_ROLE[role]}
    if eligible:
        citation["field"] = {"type": "string", "enum": eligible}
    else:
        schema["properties"]["evidence_cited"]["maxItems"] = 0
    evidence = {"tool": f"inspect_{role}", "view": view, "citation_values": citation_index(view),
                "rule_checks": rule_checks(view, role, policy)}
    return {"model": config["model"], "think": False, "stream": False,
            "options": config["options"], "format": schema,
            "messages": [{"role": "system", "content": prompt + "\nSchema:\n" + json.dumps(schema)},
                         {"role": "user", "content": json.dumps(evidence, allow_nan=False)}]}


def run_case(case, role, config, policy, transport=http_chat, origin="live", event_sink=None,
             request_builder=build_request, before_call=None, report_verifier=verify_report):
    validate_config(config)
    if origin not in ("live", "mock") or role not in EVIDENCE_TOOLS:
        raise ValueError("Invalid transport origin or specialist role")
    started = time.perf_counter()
    # Version 2 adds response_content (the returned answer only) so a committed call can be replayed exactly.
    trace = {"trace_version": 2, "stage": "single_specialist_smoke", "case_id": case.case_id,
             "split": case.split, "source_line": case.line_number, "role": role, "cause": CAUSE_BY_ROLE[role],
             "origin": origin, "execution_status": "running", "report": None, "verification": None,
             "agent_calls": 0, "tool_calls": 0, "prompt_tokens": None, "completion_tokens": None,
             "events": [], "config": config, "policy": policy,
             "limits": {"max_calls": 1, "retries": 0, "timeout_s": config["timeout_s"],
                        "max_request_bytes": config["max_request_bytes"], "max_response_bytes": config["max_response_bytes"]},
             "final_relay_verdict": None,
             "limitations": ["single role only; final arbitration/correction/debate are not this smoke stage",
                             "socket timeout is not a case-wide wall-time budget; T09 adds case-wide limits"]}

    def save(event):
        trace["events"].append(event)
        trace["runtime_s"] = time.perf_counter() - started
        if event_sink:
            event_sink(trace)

    save({"action": "start", "origin": origin})
    try:
        view = EVIDENCE_TOOLS[role](case)
        trace["tool_calls"] = 1
        trace["evidence"] = view
        save({"action": "tool", "tool": f"inspect_{role}", "status": view["status"]})
        if case.status == "invalid_input":
            raise ModelError("invalid_input", "Cannot diagnose an invalid evidence envelope")
        payload = request_builder(view, role, config, policy)
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        if len(body) > config["max_request_bytes"]:
            raise ModelError("input_limit", "Request exceeds the configured byte limit")
        trace["request"] = payload
        trace["request_sha256"] = hashlib.sha256(body).hexdigest()
        if before_call:
            before_call(payload)
        trace["agent_calls"] = 1
        save({"action": "model_request", "model": config["model"], "request_sha256": trace["request_sha256"]})
        response = transport(config, payload)
        # Apply response byte bounds to injected/mock transports as well.
        if len(json.dumps(response, allow_nan=False).encode("utf-8")) > config["max_response_bytes"]:
            raise ModelError("response_limit", "Service response exceeds the byte limit")
        content, metadata = response_content(response, config)
        trace.update(prompt_tokens=metadata["prompt_tokens"], completion_tokens=metadata["completion_tokens"])
        trace["response"] = metadata
        trace["response_content"] = content
        trace["response_content_sha256"] = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if metadata["returned_model"] is not None and metadata["returned_model"] != config["model"]:
            raise ModelError("model_mismatch", "Service returned a different model identity")
        if not metadata["done"] or metadata["done_reason"] == "length" or (
            metadata["completion_tokens"] is not None and metadata["completion_tokens"] > config["options"]["num_predict"]
        ):
            raise ModelError("output_limit", "Incomplete or output-budget-limited model response")
        try:
            raw = strict_json(content)
            report = AgentReport.model_validate(raw)
            if report.agent != role or report.cause != CAUSE_BY_ROLE[role]:
                raise ValueError("Dispatched role mismatch")
            if not math.isclose(report.coverage, view["coverage"]["fraction"], abs_tol=policy["citation_tolerance"], rel_tol=0):
                raise ValueError("Coverage mismatch")
            if view["coverage"]["fraction"] == 0 and (not report.abstain or report.score != 0 or report.confidence != 0 or report.evidence_cited):
                raise ValueError("Unavailable causal evidence requires neutral abstention")
        except (ValueError, TypeError):
            raise ModelError("invalid_report", "Report failed JSON/schema/role/coverage validation") from None
        trace["report"] = report.model_dump()
        trace["verification"] = report_verifier(case, role, trace["report"], policy)
        trace["execution_status"] = "completed"
        save({"action": "report_validation", "status": "passed", "citation_requery_requested": trace["verification"]["requery"]})
    except ModelError as error:
        trace.update(execution_status=error.status, error=str(error))
        save({"action": "failure", "status": error.status})
    except (OSError, ValueError, TypeError):
        trace.update(execution_status="invalid_service_response", error="Invalid model response or local transport failure")
        save({"action": "failure", "status": trace["execution_status"]})
    return trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=[DEFAULT_TRAIN_SPLIT], default=DEFAULT_TRAIN_SPLIT)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--role", choices=EVIDENCE_TOOLS, default="congestion")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/diagnosis.json")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--mock-response", type=Path, help="Explicit synthetic Ollama response fixture; no network calls.")
    parser.add_argument("--environment", type=Path, help="Optional T02 record linked by hash; not sent to the model.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        # Do not let an output directory overlap or contain any input file.
        inputs = [args.archive, args.config, args.policy, PROMPT]
        inputs += [p for p in (args.mock_response, args.environment) if p]
        output = args.output_dir.resolve()
        if any(p.resolve() == output or output in p.resolve().parents for p in inputs):
            raise ValueError("Trace directory overlaps an input")
        if output.exists() and any(output.iterdir()):
            raise ValueError("Use a new/empty trace directory; previous attempts are retained")
        config = validate_config(strict_json(args.config.read_text(encoding="utf-8-sig")))
        policy = load_policy(args.policy)
        case = load_case(args.archive, args.split, args.case_id)
        origin = "mock" if args.mock_response else "live"
        fixture = strict_json(args.mock_response.read_text(encoding="utf-8")) if args.mock_response else None
        transport = (lambda config, payload: fixture) if args.mock_response else http_chat
        run_id = "T05-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        provenance = {"run_id": run_id, "task": "T05", "purpose": "mock integration" if origin == "mock" else "training smoke",
                      "recorded_at_utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
                      "command": [sys.executable, "-m", "iov_diagnosis.diagnose", *sys.argv[1:]],
                      "git_revision": _git_revision(),
                      "config_sha256": digest(args.config), "policy_sha256": digest(args.policy),
                      "prompt_sha256": digest(PROMPT), "contract_sha256": digest(ROOT / "configs/evidence_contract.json"),
                      "archive_sha256": digest(args.archive), "schema": AgentReport.model_json_schema(),
                      "environment_sha256": digest(args.environment) if args.environment else None,
                      "fixture_sha256": digest(args.mock_response) if args.mock_response else None,
                      "source_sha256": {name: digest(ROOT / "iov_diagnosis" / name) for name in ("diagnose.py", "ollama.py", "decision.py", "data.py", "evidence.py")}}

        def checkpoint(trace):
            write_json(output / "trace.json", {**trace, **provenance})
        result = run_case(case, args.role, config, policy, transport, origin, checkpoint)
        checkpoint(result)
        # A replay needs no server and performs no new model call.
        write_json(output / "reports.json", {"origin": origin + "_single_specialist", "case_id": case.case_id,
                   "split": case.split, "execution_status": result["execution_status"],
                   "reports": {args.role: result["report"]} if result["report"] else {}})
        write_json(output / "run_manifest.json", {"run_id": run_id, "task": "T05", "origin": origin,
                   "execution_status": result["execution_status"], "expected_cases": 1, "predicted_reports": int(result["report"] is not None),
                   "failed_cases": int(result["execution_status"] != "completed"), "agent_calls": result["agent_calls"],
                   "tool_calls": result["tool_calls"], "runtime_s": result["runtime_s"],
                   "artifacts_sha256": {name: digest(output / name) for name in ("trace.json", "reports.json")}, **provenance})
        print(f"{origin}: {result['execution_status']}; {args.role} report; trace {output / 'trace.json'}")
        return 0 if result["execution_status"] == "completed" else 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Diagnosis smoke failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
