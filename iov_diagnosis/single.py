"""B3: one structured model call over the union of the four permitted views."""

import hashlib
import json
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .data import ROOT
from .decision import citation_index, domain_rules, rule_checks
from .evidence import EVIDENCE_TOOLS
from .ledger import MockLedger
from .ollama import ModelError, response_content, strict_json, validate_config, http_chat
from .validation import validate_numeric
from .workflow import Budget, validate_workflow

PROMPT = ROOT / "prompts/single_agent.txt"


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    field: str
    value: float | int

    @model_validator(mode="after")
    def finite(self):
        validate_numeric(self.value, {"path": "fact.value", "kind": "number"})
        return self


class SingleReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    diagnosis: Literal["benign", "malicious", "insufficient_evidence"]
    confidence: float = Field(ge=0, le=1)
    evidence_cited: list[Fact] = Field(max_length=32)
    rationale: str = Field(max_length=2000)


def all_evidence(case, policy):
    views = {role: tool(case) for role, tool in EVIDENCE_TOOLS.items()}
    index = {}
    for view in views.values():
        for reference, value in citation_index(view).items():
            if reference in index and index[reference] != value:
                raise ValueError("Conflicting copies of an observation")
            index[reference] = value
    # Same deterministic comparisons each specialist receives, for all four roles (comparator parity, B15).
    return {"method": "single_agent", "views": views, "loss_summary": views["link"]["loss_summary"],
            "citation_values": index, "rule_checks": {role: rule_checks(view, role, policy) for role, view in views.items()}}


def run_single(case, model, policy, workflow, transport=http_chat, origin="live", event_sink=None):
    validate_config(model); validate_workflow(workflow, policy)
    if origin not in ("mock", "live"):
        raise ValueError("Unknown origin")
    started = time.monotonic()
    limits = {**workflow, "max_calls": 1, "max_turns": 1, "max_corrections": 0}
    budget = Budget(limits, model, transport)
    result = {"stage": "single_agent", "origin": origin, "case_id": case.case_id, "split": case.split,
              "execution_status": "running", "diagnosis": None, "report": None, "agent_calls": 0,
              "tool_calls": 0, "prompt_tokens": None, "completion_tokens": None, "events": []}

    def save(action):
        result.update(runtime_s=time.monotonic()-started, budget=budget.snapshot())
        result["events"].append({"action": action})
        if event_sink:
            event_sink(result)
    save("start")
    try:
        if case.status == "invalid_input":
            raise ModelError("invalid_input", "Invalid evidence envelope")
        evidence = all_evidence(case, policy)
        result["tool_calls"] = 4
        request = {"model": model["model"], "stream": False, "think": False, "options": model["options"],
                   "format": SingleReport.model_json_schema(), "messages": [
                       {"role": "system", "content": PROMPT.read_text(encoding="utf-8").replace("$THRESHOLDS", domain_rules(policy)) + "\nSchema:\n" + json.dumps(SingleReport.model_json_schema())},
                       {"role": "user", "content": json.dumps(evidence, allow_nan=False)}]}
        encoded = json.dumps(request, allow_nan=False).encode()
        result.update(request=request, request_sha256=hashlib.sha256(encoded).hexdigest())
        if len(encoded) > model["max_request_bytes"]:
            raise ModelError("input_limit", "Request exceeds configured byte limit")
        budget.claim(request)
        result["agent_calls"] = 1
        save("model_request")
        response = budget.invoke(model, request)
        if len(json.dumps(response, allow_nan=False).encode()) > model["max_response_bytes"]:
            raise ModelError("response_limit", "Response exceeds configured byte limit")
        content, metadata = response_content(response, model)
        result.update(response=metadata, prompt_tokens=metadata["prompt_tokens"], completion_tokens=metadata["completion_tokens"],
                      response_content_sha256=hashlib.sha256(content.encode()).hexdigest())
        if metadata["returned_model"] is not None and metadata["returned_model"] != model["model"]:
            raise ModelError("model_mismatch", "Different returned model")
        if not metadata["done"] or metadata["done_reason"] == "length":
            raise ModelError("output_limit", "Incomplete response")
        try:
            report = SingleReport.model_validate(strict_json(content))
        except (ValueError, TypeError):
            raise ModelError("invalid_report", "Invalid single-agent schema") from None
        budget.check_time()
        if budget.stop_reason:
            raise ModelError(budget.stop_reason, "Case budget stopped execution")
        result.update(execution_status="completed", diagnosis=report.diagnosis, report=report.model_dump())
        save("validated_report")
    except ModelError as error:
        result.update(execution_status=budget.stop_reason or error.status, error=str(error))
    except (ValueError, TypeError, OSError):
        result.update(execution_status="invalid_service_response", error="Malformed response or transport failure")
    result["simulated_ledger_event"] = MockLedger(policy["ledger_reputation_penalty"]).apply(
        f"{case.split}:{case.case_id}", "case-local-relay", result["diagnosis"], workflow["simulated_reward"], result["execution_status"])
    save("finalize")
    return result
