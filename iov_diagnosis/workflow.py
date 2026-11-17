"""Bounded LangGraph correction/debate workflow; no scoring or hidden truth."""

from copy import deepcopy
import json
import math
from queue import Queue, Empty
from threading import Thread
import time
from typing import Any, TypedDict

from langgraph.graph import StateGraph, START, END

from .data import ROOT
from .decision import arbitrate, repair_guidance, triage, triage_decision, verify_report, witness_gate
from .diagnose import build_request, run_case
from .ledger import MockLedger
from .ollama import ModelError, http_chat, validate_config
from .specialists import ROLES

CORRECTION_PROMPT = ROOT / "prompts/correction.txt"
DEBATE_PROMPT = ROOT / "prompts/debate.txt"


def validate_workflow(config, policy):
    keys = {"version", "max_calls", "max_turns", "max_corrections", "max_debate_rounds", "max_seconds",
            "max_total_tokens", "debate_margin", "simulated_reward"}
    if not isinstance(config, dict) or set(config) != keys or type(config["version"]) is not int or config["version"] != 1:
        raise ValueError("Unknown/incomplete T09 configuration")
    for key, low, high in (("max_calls", 1, 12), ("max_turns", 1, 12), ("max_corrections", 0, 4),
                           ("max_debate_rounds", 1, 1), ("max_total_tokens", 1, 1000000)):
        if type(config[key]) is not int or not low <= config[key] <= high:
            raise ValueError("Invalid bounded workflow parameter: " + key)
    if type(config["max_seconds"]) not in (int, float) or not math.isfinite(config["max_seconds"]) or not 0 < config["max_seconds"] <= 3600:
        raise ValueError("Invalid case-wide deadline")
    if config["debate_margin"] != .15 or policy["debate_margin"] != .15:
        raise ValueError("The final proposal requires a strict 0.15 debate margin")
    if type(config["simulated_reward"]) not in (int, float) or not math.isfinite(config["simulated_reward"]) or config["simulated_reward"] < 0:
        raise ValueError("Invalid simulated reward")


class Budget:
    def __init__(self, config, model, transport, clock=time.monotonic):
        self.config, self.model, self.transport, self.clock = config, model, transport, clock
        self.started = clock()
        self.calls = self.turns = self.reserved = self.known = self.unknown = 0
        self.stop_reason = None
        self.local_wait_expired = False

    def remaining(self):
        return self.config["max_seconds"] - (self.clock() - self.started)

    def check_time(self):
        if self.remaining() <= 0:
            self.stop_reason = "case_timeout"
        return not self.stop_reason

    def claim(self, request):
        if not self.check_time():
            raise ModelError(self.stop_reason, "Case budget stopped further calls")
        reserve = self.model["options"]["num_ctx"] + self.model["options"]["num_predict"]
        if self.calls >= self.config["max_calls"] or self.turns >= self.config["max_turns"]:
            self.stop_reason = "call_limit" if self.calls >= self.config["max_calls"] else "turn_limit"
        elif self.reserved + reserve > self.config["max_total_tokens"]:
            self.stop_reason = "token_limit"
        if self.stop_reason:
            raise ModelError(self.stop_reason, "Case budget stopped further calls")
        self.calls += 1
        self.turns += 1
        self.reserved += reserve

    def invoke(self, config, request):
        if not self.check_time():
            raise ModelError(self.stop_reason, "Case deadline expired before transport")
        remaining = self.remaining()
        bounded_config = deepcopy(config)
        bounded_config["timeout_s"] = min(config["timeout_s"], remaining)
        outcome = Queue(maxsize=1)

        def worker():
            try:
                outcome.put((True, self.transport(bounded_config, deepcopy(request))))
            except Exception as error:
                outcome.put((False, error))
        # Only the parent mutates budgets/traces. A late response cannot alter them.
        Thread(target=worker, daemon=True).start()
        try:
            ok, value = outcome.get(timeout=max(remaining, .000001))
        except Empty:
            self.stop_reason, self.local_wait_expired = "case_timeout", True
            self.unknown += 1
            raise ModelError("case_timeout", "Local case deadline expired; no further calls will be made") from None
        if not ok:
            self.unknown += 1
            raise value
        self.check_time()
        counts = [value.get(key) if isinstance(value, dict) else None for key in ("prompt_eval_count", "eval_count")]
        valid = [type(count) is int and count >= 0 for count in counts]
        self.known += sum(count for count, usable in zip(counts, valid) if usable)
        if not all(valid):
            self.unknown += 1
        if (valid[0] and counts[0] > config["options"]["num_ctx"]) or (
            valid[1] and counts[1] > config["options"]["num_predict"]
        ) or self.known > self.config["max_total_tokens"]:
            self.stop_reason = "token_limit"
        return value

    def snapshot(self):
        return {"admitted_calls": self.calls, "turns": self.turns, "reserved_tokens": self.reserved,
                "known_token_subtotal": self.known, "unmeasured_calls": self.unknown,
                "stop_reason": self.stop_reason, "remaining_s": max(0, self.remaining()),
                "local_wait_expired": self.local_wait_expired,
                "token_rule": "Reserve num_ctx + num_predict for every admitted call, without refunds; validate measured counts if available."}


class Context:
    def __init__(self, case, model, policy, config, transport, origin, sink, clock, verifier_enabled=True):
        validate_config(model)
        validate_workflow(config, policy)
        if origin not in ("live", "mock"):
            raise ValueError("Invalid origin")
        if type(verifier_enabled) is not bool:
            raise ValueError("verifier_enabled must be boolean")
        self.verifier_enabled = verifier_enabled
        self.case, self.model, self.policy, self.config = case, model, policy, config
        self.origin, self.sink = origin, sink
        self.budget = Budget(config, model, transport, clock)
        self.reports, self.verified = {}, {}
        self.provisional = None
        self.debate_snapshot = None
        self.triage = triage(case, policy)
        self.result = {"trace_version": 1, "stage": "bounded_collaborative_diagnosis", "origin": origin,
                       "case_id": case.case_id, "split": case.split, "source_line": case.line_number,
                       "execution_status": "running", "diagnosis": None, "events": [], "attempts": [],
                       "verifier_enabled": verifier_enabled,
                       "arbitrations": [], "revisions": [], "corrections": [], "debate_rounds": 0,
                       "triage": deepcopy(self.triage),
                       "model_config": deepcopy(model), "workflow_config": deepcopy(config), "policy": deepcopy(policy),
                       "limitations": ["token reservation assumes the server respects configured context/output caps",
                                       "local deadline cannot confirm remote GPU cancellation; late responses are ignored",
                                       "serialization/checkpoint overhead may slightly exceed a local deadline"]}

    def save(self, action, **fields):
        self.result.update(reports=deepcopy(self.reports), verified_reports=deepcopy(self.verified),
                           budget=self.budget.snapshot(), runtime_s=self.budget.clock() - self.budget.started,
                           agent_calls=sum(a.get("trace", {}).get("agent_calls", 0) for a in self.result["attempts"]),
                           tool_calls=sum(a.get("trace", {}).get("tool_calls", 0) for a in self.result["attempts"]))
        self.result["events"].append({"action": action, **fields})
        if self.sink:
            self.sink(self.result)

    def correction_roles(self):
        if not self.verifier_enabled:
            return []
        return [role for role in ROLES if role not in self.reports or self.verified[role]["requery"]]

    def verify(self, case, role, report, policy):
        if self.verifier_enabled:
            return verify_report(case, role, report, policy)
        # Structural role/cause/coverage checks remain in the adapter. No citation
        # is claimed to have passed when the citation verifier is disabled.
        return {"agent": role, "cause": report["cause"], "score": report["score"],
                "confidence": report["confidence"], "coverage": report["coverage"],
                "verification": 1., "coverage_matches": True,
                "assessed": not report["abstain"] and report["coverage"] > 0,
                "abstain": report["abstain"] or report["coverage"] == 0,
                "passed_citations": [], "checks": [], "requery": False,
                "rationale": report["rationale"], "verification_mode": "disabled_neutral"}

    def arbitrate(self):
        return arbitrate(self.verified, witness_gate(self.case, self.policy), self.policy)

    def attempt(self, role, phase, context=None):
        entry = {"index": len(self.result["attempts"]), "role": role, "phase": phase}
        self.result["attempts"].append(entry)

        def builder(view, role, config, policy=None):
            request = build_request(view, role, config, policy)
            if phase != "first":
                path = CORRECTION_PROMPT if phase == "correction" else DEBATE_PROMPT
                request["messages"][0]["content"] += "\n" + path.read_text(encoding="utf-8")
            data = json.loads(request["messages"][1]["content"])
            data["orchestration_context"] = {"phase": phase, **deepcopy(context or {})}
            request["messages"][1]["content"] = json.dumps(data, allow_nan=False)
            return request

        def checkpoint(trace):
            entry["trace"] = deepcopy(trace)
            self.save("attempt_checkpoint", role=role, phase=phase, status=trace["execution_status"])
        trace = run_case(self.case, role, self.model, self.policy, self.budget.invoke, self.origin,
                         checkpoint, request_builder=builder, before_call=self.budget.claim, report_verifier=self.verify)
        entry["trace"] = trace
        self.budget.check_time()
        self.save("attempt_complete", role=role, phase=phase, status=trace["execution_status"])
        return trace

    def accept(self, role, trace):
        if trace["execution_status"] == "completed":
            self.reports[role], self.verified[role] = trace["report"], trace["verification"]
            return True
        return False


class State(TypedDict):
    context: Any


def initial(state):
    ctx = state["context"]
    ctx.save("graph_node", node="initial")
    if ctx.triage["closed"]:
        ctx.save("triage_closed", observed_shortfall_fraction=ctx.triage["observed_shortfall_fraction"])
        return state
    if ctx.case.status != "invalid_input":
        for role in ROLES:
            if not ctx.budget.check_time():
                break
            ctx.accept(role, ctx.attempt(role, "first"))
    return state


def after_initial(state):
    ctx = state["context"]
    if ctx.case.status == "invalid_input" or ctx.triage["closed"] or not ctx.budget.check_time():
        return "finalize"
    return "correct" if ctx.correction_roles() and ctx.config["max_corrections"] else "arbitrate"


def correct(state):
    ctx = state["context"]
    ctx.save("graph_node", node="correct")
    for role in ctx.correction_roles()[:ctx.config["max_corrections"]]:
        if not ctx.budget.check_time():
            break
        feedback = {"previous_report": deepcopy(ctx.reports.get(role)),
                    "validation_feedback": deepcopy(ctx.verified.get(role, {"error": "No valid report from the first attempt"}))}
        if role in ctx.verified:
            feedback["repair_guidance"] = repair_guidance(ctx.case, role, ctx.reports.get(role), ctx.verified[role], ctx.policy)
        trace = ctx.attempt(role, "correction", feedback)
        accepted = ctx.accept(role, trace)
        ctx.result["corrections"].append({"role": role, "accepted": accepted,
                                          "status": trace["execution_status"], "fallback_retained": not accepted and role in ctx.reports})
        ctx.save("correction_complete", role=role, accepted=accepted)
    return state


def first_arbitration(state):
    ctx = state["context"]
    ctx.save("graph_node", node="arbitrate")
    if ctx.budget.check_time() and len(ctx.reports) == 4:
        ctx.provisional = ctx.arbitrate()
        ctx.result["arbitrations"].append(deepcopy(ctx.provisional))
        ctx.save("first_arbitration", diagnosis=ctx.provisional["diagnosis"], debate_requested=ctx.provisional["debate_requested"])
    return state


def after_arbitration(state):
    ctx = state["context"]
    return "debate" if ctx.budget.check_time() and ctx.provisional and ctx.provisional["debate_requested"] else "finalize"


def debate(state):
    ctx = state["context"]
    ctx.result["debate_rounds"] = 1
    ctx.debate_snapshot = deepcopy(ctx.reports)
    frozen = deepcopy(ctx.verified)
    ctx.save("graph_node", node="debate")
    for role in ROLES:
        if not ctx.budget.check_time():
            break
        peers = [{"cause": frozen[other]["cause"], "score": frozen[other]["score"],
                  "passed_citations": deepcopy(frozen[other]["passed_citations"])} for other in ROLES if other != role]
        trace = ctx.attempt(role, "debate", {"peers": peers})
        accepted, reason = False, "invalid_revision; pre-debate report retained"
        if trace["execution_status"] == "completed":
            changed = trace["report"]["score"] != ctx.debate_snapshot[role]["score"]
            guard = trace["verification"]
            if changed and not ctx.verifier_enabled:
                # Assignment-2's own-view debate safeguard remains mandatory.
                guard = verify_report(ctx.case, role, trace["report"], ctx.policy)
                ctx.result["attempts"][-1]["debate_guard"] = guard
            if changed and not guard["passed_citations"]:
                reason = "changed_score_without_verified_own_view_citation"
            else:
                accepted = ctx.accept(role, trace)
                reason = "accepted_and_reverified"
        ctx.result["revisions"].append({"role": role, "accepted": accepted, "reason": reason,
                                        "status": trace["execution_status"]})
        ctx.save("revision_disposition", role=role, accepted=accepted, reason=reason)
    return state


def finalize(state):
    ctx = state["context"]
    ctx.budget.check_time()
    status = "invalid_input" if ctx.case.status == "invalid_input" else ctx.budget.stop_reason
    if not status and not ctx.triage["closed"] and len(ctx.reports) != 4:
        status = "failed"
    if not status and ctx.triage["closed"]:
        decision = triage_decision(ctx.triage)
        decision["debate_condition_after_review"] = False
        decision["debate_rounds_used"] = 0
    elif status:
        decision = {"diagnosis": None, "execution_status": status,
                    "justification": "No substantive verdict after execution/budget failure"}
    else:
        decision = ctx.arbitrate() if ctx.result["debate_rounds"] else deepcopy(ctx.provisional)
        if ctx.result["debate_rounds"]:
            ctx.result["arbitrations"].append(deepcopy(decision))
        decision["debate_condition_after_review"] = decision["debate_requested"]
        decision["debate_requested"] = False
        decision["debate_rounds_used"] = ctx.result["debate_rounds"]
    if not ctx.budget.check_time() and decision["execution_status"] == "completed":
        decision = {"diagnosis": None, "execution_status": ctx.budget.stop_reason,
                    "justification": "Case deadline expired before finalization"}
    ctx.result.update(decision=decision, diagnosis=decision["diagnosis"], execution_status=decision["execution_status"])
    ctx.result["simulated_ledger_event"] = MockLedger(ctx.policy["ledger_reputation_penalty"]).apply(
        f"{ctx.case.split}:{ctx.case.case_id}", "case-local-relay", decision["diagnosis"], ctx.config["simulated_reward"], decision["execution_status"])
    ctx.save("finalize", status=decision["execution_status"], diagnosis=decision["diagnosis"])
    return state


def build_graph():
    graph = StateGraph(State)
    for name, function in (("initial", initial), ("correct", correct), ("arbitrate", first_arbitration), ("debate", debate), ("finalize", finalize)):
        graph.add_node(name, function)
    graph.add_edge(START, "initial")
    graph.add_conditional_edges("initial", after_initial, {"correct": "correct", "arbitrate": "arbitrate", "finalize": "finalize"})
    graph.add_edge("correct", "arbitrate")
    graph.add_conditional_edges("arbitrate", after_arbitration, {"debate": "debate", "finalize": "finalize"})
    graph.add_edge("debate", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


def run_workflow(case, model_config, policy, config, transport=http_chat, origin="live", event_sink=None, clock=time.monotonic, verifier_enabled=True):
    ctx = Context(case, model_config, policy, config, transport, origin, event_sink, clock, verifier_enabled)
    ctx.save("start")
    build_graph().invoke({"context": ctx}, {"recursion_limit": 16})
    return ctx.result
