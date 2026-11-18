"""Deterministic checking and arbitration of single-cause specialist reports."""

import json
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .data import DEFAULT_POLICY, ROOT
from .evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS, shared_loss_summary
from .validation import validate_numeric


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    field: str
    value: float | int
    supports: Literal["link", "congestion", "mobility", "malicious"]
    stance: Literal["supports", "opposes"] = "supports"

    @model_validator(mode="after")
    def finite_value(self):
        validate_numeric(self.value, {"path": "citation.value", "kind": "number"})
        return self


class AgentReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    agent: Literal["link", "congestion", "mobility", "witness"]
    cause: Literal["link", "congestion", "mobility", "malicious"]
    score: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    coverage: float = Field(ge=0, le=1)
    evidence_cited: list[Citation] = Field(max_length=32)
    abstain: bool
    rationale: str = Field(max_length=2000)

    @model_validator(mode="after")
    def own_cause(self):
        if self.cause != CAUSE_BY_ROLE[self.agent]:
            raise ValueError("Report must score the agent's assigned cause")
        return self


RATIO_KEYS = ("theta_high", "theta_benign", "kappa_min", "K_min", "verification_min",
              "witness_shortfall", "witness_fraction_spread", "ledger_reputation_penalty", "negligible_loss_fraction",
              "gate_witness_shortfall", "gate_contradiction_shortfall")
RSSI_KEYS = ("weak_rssi_dbm", "monitor_min_rssi_dbm")
# Optional single-monitor gate path (refinement B20 candidate); all three unset or null disables it.
SINGLE_MONITOR_KEYS = ("gate_single_monitor_shortfall", "gate_single_monitor_max_queue_drop_claim",
                       "gate_single_monitor_max_heading_change")
QUEUE_DROP_CLAIM = "raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent"
HEADING_ADVERTISED = "raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg#observed_total_heading_change_deg"
NONNEGATIVE_KEYS = ("citation_tolerance", "debate_margin", "queue_percent", "queue_drop_percent", "delay_ms",
                    "route_changes", "speed_mps", "heading_change_deg")


def load_policy(path=DEFAULT_POLICY):
    policy = json.loads(Path(path).read_text(encoding="utf-8"))
    unset = [key for key in (*RATIO_KEYS, *NONNEGATIVE_KEYS, *RSSI_KEYS, "allow_local_monitor") if policy.get(key) is None]
    if unset:
        raise ValueError("Decision policy settings are not set: " + ", ".join(unset))
    if not isinstance(policy["allow_local_monitor"], bool):
        raise ValueError("allow_local_monitor must be boolean")
    for key in RATIO_KEYS:
        if type(policy[key]) not in (int, float) or not math.isfinite(policy[key]) or not 0 <= policy[key] <= 1:
            raise ValueError(f"Invalid policy parameter {key}")
    for key in NONNEGATIVE_KEYS:
        if type(policy[key]) not in (int, float) or not math.isfinite(policy[key]) or policy[key] < 0:
            raise ValueError(f"Invalid policy parameter {key}")
    for key in RSSI_KEYS:
        if type(policy[key]) not in (int, float) or not math.isfinite(policy[key]):
            raise ValueError("Invalid RSSI policy")
    if policy["gate_contradiction_shortfall"] > policy["gate_witness_shortfall"]:
        raise ValueError("gate_contradiction_shortfall must not exceed gate_witness_shortfall")
    single = [policy.get(key) for key in SINGLE_MONITOR_KEYS]
    if any(value is not None for value in single):
        if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in single):
            raise ValueError("Single-monitor gate settings must all be set to finite non-negative numbers")
        if not policy["witness_shortfall"] <= single[0] <= 1:
            raise ValueError("gate_single_monitor_shortfall must lie between witness_shortfall and 1")
    return policy


def citation_index(view):
    index = {}
    for item in view["observations"]:
        if item["status"] not in ("available", "partial"):
            continue
        if isinstance(item["value"], (int, float)):
            index[item["reference"]] = item["value"]
        for key, value in item.get("summary", {}).items():
            if type(value) in (int, float):
                index[item["reference"] + "#" + key] = value
    loss = view["loss_summary"]["observed_shortfall_fraction"]
    if loss["status"] == "available":
        index[loss["reference"]] = loss["value"]
    if view["role"] == "witness":
        for ratio in [view["local_observed_forwarding_ratio"], *view["neighbor_observed_forwarding_ratios"]]:
            if ratio["status"] == "available":
                index[ratio["references"][0].rsplit(".", 1)[0] + ".observed_shortfall_fraction"] = 1 - ratio["value"]
    return index


def supports_cause(reference, value, role, policy):
    """Return None for facts with no configured causal interpretation."""
    if role == "link" and reference.endswith("#mean") and "rssi" in reference:
        return value <= policy["weak_rssi_dbm"]
    if role == "congestion":
        for suffix, threshold in (("queue_occupancy_percent_samples#mean", "queue_percent"),
                                  ("queue_drop_percent", "queue_drop_percent"),
                                  ("avg_forwarding_delay_ms", "delay_ms")):
            if reference.endswith(suffix):
                return value >= policy[threshold]
    if role == "mobility":
        for suffix, threshold in (("observed_route_change_count", "route_changes"),
                                  ("speed_samples_mps#mean", "speed_mps"),
                                  ("heading_samples_deg#observed_total_heading_change_deg", "heading_change_deg")):
            if reference.endswith(suffix):
                return value >= policy[threshold]
    if role == "witness" and reference.endswith(".observed_shortfall_fraction") and reference.startswith("raw_sources."):
        return value >= policy["witness_shortfall"]
    return None


def rule_for(reference, role):
    """(comparison, policy key, unit) of the direction rule for a reference, mirroring supports_cause; None if none."""
    if role == "link" and reference.endswith("#mean") and "rssi" in reference:
        return "<=", "weak_rssi_dbm", " dBm"
    for rule_role, suffix, key, unit in (
            ("congestion", "queue_occupancy_percent_samples#mean", "queue_percent", "%"),
            ("congestion", "queue_drop_percent", "queue_drop_percent", "%"),
            ("congestion", "avg_forwarding_delay_ms", "delay_ms", " ms"),
            ("mobility", "observed_route_change_count", "route_changes", " changes"),
            ("mobility", "speed_samples_mps#mean", "speed_mps", " m/s"),
            ("mobility", "heading_samples_deg#observed_total_heading_change_deg", "heading_change_deg", " degrees")):
        if role == rule_role and reference.endswith(suffix):
            return ">=", key, unit
    if role == "witness" and reference.endswith(".observed_shortfall_fraction") and reference.startswith("raw_sources."):
        return ">=", "witness_shortfall", ""
    return None


SUMMARY_SUFFIXES = ("", "#mean", "#observed_total_heading_change_deg")


def observer(reference, view):
    """Who made the observation behind a reference: kept distinct so claims and observations are not merged."""
    if "watchdog_reports[" in reference:
        prefix = reference.split(".observed_shortfall_fraction")[0].split("#")[0].rsplit(".", 1)[0] if not reference.endswith(".observed_shortfall_fraction") else reference.rsplit(".", 1)[0]
        monitor = next((item.get("monitor") for item in view["observations"] if item["reference"].startswith(prefix + ".")), None)
        return "neighbor_watchdog" + (":" + monitor if monitor else "")
    base = reference.split("#")[0]
    if base.endswith(".observed_shortfall_fraction"):
        return "local_watchdog"
    item = next((item for item in view["observations"] if item["reference"] == base), None)
    return item["provenance"] if item else None


def rule_checks(view, role, policy):
    """Deterministic threshold comparisons for a role's rule-bearing evidence (refinement B15).

    Observed facts computed by the tool, not explanations. For every citable value: the observer, value, threshold,
    whether the comparison holds and which way that points for the role's cause; stale or unknown-age neighbor reports
    are marked as unable to verify. Every rule-bearing reference that is missing, null, empty or invalid is listed as
    unavailable: it is neither evidence for nor against the cause, and it lowers coverage. Source references and values
    are unchanged. Shared loss context has no rule and never appears."""
    index = citation_index(view)
    duration = index.get("window.duration_s")
    cause = CAUSE_BY_ROLE[role]
    checks = []
    for reference in eligible_citations(view, role, policy):
        op, key, unit = rule_for(reference, role)
        value, threshold = index[reference], policy[key]
        holds = supports_cause(reference, value, role, policy)
        if holds != (value <= threshold if op == "<=" else value >= threshold):
            raise AssertionError("rule_for disagrees with supports_cause")
        entry = {"reference": reference, "observer": observer(reference, view), "available": True,
                 "value": value, "holds": holds,
                 "statement": (f"{value:g}{unit} {op} {threshold:g}{unit} is {'true' if holds else 'false'}: "
                               f"this value {'favours' if holds else 'goes against'} {cause} "
                               f"(stance {'supports' if holds else 'opposes'})")}
        if role == "witness" and "watchdog_reports[" in reference:
            age = index.get(reference.rsplit(".", 1)[0] + ".report_age_s")
            if age is None or duration is None or age > duration:
                entry["verifiable"] = False
                entry["statement"] += "; this neighbor report is stale or of unknown age, so a citation of it cannot verify"
        checks.append(entry)
    unavailable = []
    for item in view["observations"]:
        if item["status"] in ("available", "partial"):
            continue
        reference = item["reference"]
        if role == "witness" and reference.endswith((".packets_overheard_received", ".packets_overheard_forwarded")):
            candidates = [reference.rsplit(".", 1)[0] + ".observed_shortfall_fraction"]
        else:
            candidates = [reference + suffix for suffix in SUMMARY_SUFFIXES]
        for candidate in candidates:
            if rule_for(candidate, role) and candidate not in index and candidate not in unavailable:
                unavailable.append(candidate)
                checks.append({"reference": candidate, "observer": item.get("provenance"), "available": False,
                               "status": item["status"],
                               "statement": f"unavailable ({item['status']}): not evidence for or against {cause}; it lowers coverage"})
    return checks


def eligible_citations(view, role, policy):
    """References in this role's view that the verifier can direction-check: the only fields a citation may name."""
    index = citation_index(view)
    return sorted(reference for reference, value in index.items()
                  if type(value) in (int, float) and math.isfinite(value) and supports_cause(reference, value, role, policy) is not None)


# Plain-language statement of supports_cause for prompts; tests keep the two consistent.
# Each entry: (reference description, comparison, policy key, unit).
DIRECTION_RULES = {
    "link": [("any RSSI summary mean (a raw_sources reference containing 'rssi' and ending in '#mean')", "<=", "weak_rssi_dbm", " dBm")],
    "congestion": [("...queue_occupancy_percent_samples#mean", ">=", "queue_percent", "%"),
                   ("...queue_drop_percent", ">=", "queue_drop_percent", "%"),
                   ("...avg_forwarding_delay_ms", ">=", "delay_ms", " ms")],
    "mobility": [("...observed_route_change_count", ">=", "route_changes", " changes"),
                 ("...speed_samples_mps#mean", ">=", "speed_mps", " m/s"),
                 ("...heading_samples_deg#observed_total_heading_change_deg", ">=", "heading_change_deg", " degrees")],
    "witness": [("each per-monitor raw_sources...observed_shortfall_fraction (local watchdog and every neighbor watchdog report)",
                 ">=", "witness_shortfall", "")],
}


def rule_condition(role, rule, policy):
    """One threshold statement shared by specialist citation rules and the single-agent prompt."""
    reference, op, key, unit = rule
    threshold = policy[key]
    # Worked examples on both sides of the cut: numeric comparisons with negative dBm values were misread in the
    # relay_train pilot (refinement B10).
    margin = max(abs(threshold) * 0.25, 0.1)
    favour, against = (threshold - margin, threshold + margin) if op == "<=" else (threshold + margin, threshold - margin)
    return (f"{reference}: the value favours {CAUSE_BY_ROLE[role]} when it is {op} {threshold:g}{unit} "
            f"(for example {favour:g}{unit} favours it and {against:g}{unit} goes against it)")


def citation_rules(role, policy):
    """Describe, for one role, which citations can verify and in which direction."""
    cause = CAUSE_BY_ROLE[role]
    lines = [f"Citation rules for {role} (these are the verifier's exact rules):"]
    for rule in DIRECTION_RULES[role]:
        lines.append(f"- {rule_condition(role, rule, policy)}; "
                     f"cite it with stance supports in that case and stance opposes otherwise.")
    lines.append("- Every other reference, including loss_summary.* and raw packet counts, has no causal direction "
                 "rule for your role and can never verify. Use such values in the rationale only, not as citations.")
    if role == "witness":
        lines.append("- A neighbor watchdog_reports[i] citation also fails when that report's report_age_s is unknown "
                     "or exceeds window.duration_s.")
    lines.append(f"Set the score from the verifiable evidence: if it mainly favours {cause}, score >= 0.5 with at least "
                 f"one supports citation; if it mainly goes against {cause}, score < 0.5 with at least one opposes citation.")
    return "\n".join(lines)


def domain_rules(policy):
    """Domain thresholds for the single-agent baseline: same statements as the specialists, no verifier mechanics."""
    lines = ["Domain thresholds used by this project (the same values the specialists receive):"]
    for role, rules in DIRECTION_RULES.items():
        for rule in rules:
            lines.append(f"- {rule_condition(role, rule, policy)}.")
    lines.append("- Shared loss context, such as loss_summary.observed_shortfall_fraction, and raw packet counts describe the loss "
                 "but cannot by themselves establish any particular cause.")
    lines.append(f"- Triage: a window whose loss_summary.observed_shortfall_fraction is at most {policy['negligible_loss_fraction']:g} "
                 "has negligible observed loss and is treated as benign normal forwarding.")
    return "\n".join(lines)


def repair_guidance(case, role, report, verification, policy):
    """Explain each failed citation and the score/stance requirement, using only the role's own view."""
    index = citation_index(EVIDENCE_TOOLS[role](case))
    cause = CAUSE_BY_ROLE[role]
    notes = []
    citations = (report or {}).get("evidence_cited", [])
    for citation, check in zip(citations, verification.get("checks", [])):
        if check["passed"]:
            continue
        field = check["field"]
        if not check["exists_in_own_view"]:
            reason = "reference is not in your citation_values"
        elif not check["value_match"]:
            reason = f"value differs from citation_values ({index[field]!r})"
        elif check["stale_or_unknown_age"]:
            reason = "neighbor report age is unknown or exceeds the window duration"
        elif citation.get("supports") != cause:
            reason = f"supports must be {cause}"
        else:
            favours = supports_cause(field, index[field], role, policy)
            if favours is None:
                reason = "this reference has no causal direction rule for your role and can never verify"
            else:
                reason = (f"under the citation rules this value {'favours' if favours else 'goes against'} {cause}, "
                          f"so it verifies only with stance {'supports' if favours else 'opposes'}")
        notes.append({"field": field, "reason": reason})
    score = (report or {}).get("score")
    needed = "supports" if score is not None and score >= 0.5 else "opposes"
    summary = (f"Your score {score} needs at least one verified {needed} citation; "
               f"otherwise your cause stays unassessed.") if score is not None else "No valid prior report."
    return {"failed_citations": notes, "requirement": summary, "rules": citation_rules(role, policy)}


def verify_report(case, role, raw_report, policy):
    view = EVIDENCE_TOOLS[role](case)
    empty = {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": 0.0, "confidence": 0.0,
             "coverage": view.get("coverage", {}).get("fraction", 0.0), "verification": 0.0,
             "assessed": False, "abstain": True, "passed_citations": [], "checks": [], "requery": True}
    try:
        report = AgentReport.model_validate(raw_report)
        if report.agent != role:
            raise ValueError("Report agent disagrees with the dispatched role")
    except ValueError:
        return {**empty, "error": "Invalid single-cause report schema or dispatched role"}
    if case.status == "invalid_input":
        return {**empty, "error": "Invalid case evidence"}
    coverage = view["coverage"]["fraction"]
    coverage_matches = math.isclose(report.coverage, coverage, abs_tol=policy["citation_tolerance"], rel_tol=0)
    index = citation_index(view)
    checks, passed = [], []
    for citation in report.evidence_cited:
        exists = citation.field in index
        matches = exists and math.isclose(index[citation.field], citation.value, rel_tol=0,
                                         abs_tol=policy["citation_tolerance"])
        support = supports_cause(citation.field, index[citation.field], role, policy) if exists else None
        direction = support is not None and support == (citation.stance == "supports") and citation.supports == report.cause
        stale = False
        if role == "witness" and "watchdog_reports[" in citation.field:
            prefix = citation.field.rsplit(".", 1)[0]
            age = index.get(prefix + ".report_age_s")
            duration = index.get("window.duration_s")
            stale = age is None or duration is None or age > duration
        accepted = exists and matches and direction and not stale
        checks.append({"field": citation.field, "exists_in_own_view": exists, "value_match": matches,
                       "direction": direction, "stale_or_unknown_age": stale, "passed": accepted})
        if accepted:
            passed.append(citation.model_dump())
    verification = len(passed) / len(checks) if checks else 0.0
    conclusion_supported = any(item["stance"] == ("supports" if report.score >= 0.5 else "opposes") for item in passed)
    assessed = conclusion_supported and coverage_matches and not report.abstain and coverage > 0
    return {**empty, "score": report.score, "confidence": report.confidence, "coverage": coverage,
            "coverage_matches": coverage_matches, "verification": verification if coverage_matches else 0.0,
            "assessed": assessed, "abstain": not assessed, "passed_citations": passed, "checks": checks,
            "rationale": report.rationale,
            "requery": not report.abstain and (not coverage_matches or not conclusion_supported or verification < policy["verification_min"])}


def witness_gate(case, policy):
    """A documented observable proxy; packet matching and clean channels remain unknown.

    A fresh, visible monitor confirms dropping at gate_witness_shortfall or above and contradicts it only below
    gate_contradiction_shortfall; between the two it is neutral. Both are gate-only settings: witness_shortfall
    remains the prompt and citation rule, and the gate runs after every model call."""
    view = EVIDENCE_TOOLS["witness"](case)
    include_local = policy["allow_local_monitor"]
    result = {"passed": False, "mode": "window_count_proxy", "qualifying_monitors": [],
              "monitor_policy": "local_and_neighbors" if include_local else "neighbors_only",
              "limitations": ["packet_matching_unavailable", "monitor_channel_conditions_unavailable",
                              "RSSI_is_a_visibility_proxy", "independence_not_established"]}
    if include_local:
        result["limitations"].append("local_neighbor_distinctness_assumed_from_source_types")
    if case.status == "invalid_input":
        return result
    index = citation_index(view)
    duration = index["window.duration_s"]
    selected = {}
    contradictory = []
    duplicates = set()
    monitor_items = [item for item in view["observations"] if item.get("monitor")]
    prefixes = {}
    for item in monitor_items:
        prefix = item["reference"].rsplit(".", 1)[0]
        prefixes[prefix] = item["monitor"]
    seen = set()
    candidates = []
    if include_local:
        local = "raw_sources.watchdog_direct_observation"
        candidates.append({
            "monitor": "local_watchdog", "source": "local_watchdog",
            "reference": local,
            "shortfall": index.get(local + ".observed_shortfall_fraction"),
            "rssi": index.get(local + ".watchdog_measured_rssi_from_node_dbm_samples#mean"),
            "age": 0,
            "age_basis": "direct observations in the current validated window",
        })
    for prefix, monitor in prefixes.items():
        if monitor in seen:
            duplicates.add(monitor)
        seen.add(monitor)
        candidates.append({
            "monitor": monitor, "source": "neighbor_watchdog", "reference": prefix,
            "shortfall": index.get(prefix + ".observed_shortfall_fraction"),
            "rssi": index.get(prefix + ".avg_rssi_from_monitored_node_dbm"),
            "age": index.get(prefix + ".report_age_s"),
            "age_basis": "reported_age_s",
        })
    for candidate in candidates:
        monitor, prefix = candidate["monitor"], candidate["reference"]
        shortfall, rssi, age = candidate["shortfall"], candidate["rssi"], candidate["age"]
        if shortfall is not None and rssi is not None and age is not None and (
            rssi >= policy["monitor_min_rssi_dbm"] and age <= duration and shortfall < policy["gate_contradiction_shortfall"]
        ):
            contradictory.append(prefix)
        if shortfall is not None and rssi is not None and age is not None and (
            shortfall >= policy["gate_witness_shortfall"] and rssi >= policy["monitor_min_rssi_dbm"] and age <= duration
        ):
            selected[monitor] = candidate
    for monitor in duplicates:
        selected.pop(monitor, None)
    result["qualifying_monitors"] = list(selected.values())
    result["monitor_checks"] = candidates
    result["contradictory_reliable_reports"] = contradictory
    fractions = [item["shortfall"] for item in selected.values()]
    spread = max(fractions) - min(fractions) if fractions else None
    result["shortfall_spread"] = spread
    consistent = spread is not None and (
        spread <= policy["witness_fraction_spread"]
        or math.isclose(spread, policy["witness_fraction_spread"], abs_tol=1e-12, rel_tol=0)
    )
    result["passed"] = not contradictory and len(fractions) >= 2 and consistent
    if policy.get("gate_single_monitor_shortfall") is not None and not result["passed"]:
        result["single_monitor_path"] = single_monitor_path(case, candidates, duplicates, duration, policy)
        result["passed"] = result["single_monitor_path"]["passed"]
    return result


def single_monitor_path(case, candidates, duplicates, duration, policy):
    """Optional gate path (refinement B20 candidate): one heavy independent observation and no benign claim.

    Passes when a fresh, visible, uniquely identified monitor observes shortfall >= gate_single_monitor_shortfall
    and the relay's own queue-drop claim and advertised heading change are both available and at or below their
    limits. A relay that claims congestion drops or reports movement keeps the two-monitor standard; a missing
    claim disables the path. The claims are unauthenticated: the path does not model a relay that lies about them."""
    strong = [c for c in candidates
              if c["monitor"] not in duplicates and None not in (c["shortfall"], c["rssi"], c["age"])
              and c["rssi"] >= policy["monitor_min_rssi_dbm"] and c["age"] <= duration
              and c["shortfall"] >= policy["gate_single_monitor_shortfall"]]
    queue_drop = citation_index(EVIDENCE_TOOLS["congestion"](case)).get(QUEUE_DROP_CLAIM)
    heading = citation_index(EVIDENCE_TOOLS["mobility"](case)).get(HEADING_ADVERTISED)
    passed = (bool(strong) and queue_drop is not None and heading is not None
              and queue_drop <= policy["gate_single_monitor_max_queue_drop_claim"]
              and heading <= policy["gate_single_monitor_max_heading_change"])
    return {"passed": passed, "strong_monitors": [c["monitor"] for c in strong],
            "queue_drop_claim": queue_drop, "heading_change_advertised": heading,
            "limitations": ["single_independent_observation", "relay_claims_unauthenticated"]}


def triage(case, policy):
    """Proposal 5.7 triage: close a window with negligible observed loss as normal forwarding without agent calls.

    Uses only the shared loss summary (local watchdog window counts). An unavailable or undefined shortfall never
    triages; the case then receives the full collaborative run."""
    loss = shared_loss_summary(case)["observed_shortfall_fraction"] if case.status != "invalid_input" else {"status": "invalid_input", "value": None}
    closed = loss["status"] == "available" and loss["value"] <= policy["negligible_loss_fraction"]
    return {"closed": closed, "observed_shortfall_fraction": loss["value"], "shortfall_status": loss["status"],
            "negligible_loss_fraction": policy["negligible_loss_fraction"],
            "rule": "observed_shortfall_fraction <= negligible_loss_fraction closes the window as benign normal forwarding"}


def triage_decision(result):
    return {"diagnosis": "benign", "execution_status": "completed", "triaged": True,
            "justification": "Negligible observed loss: closed as normal forwarding at triage without agent calls",
            "triage": result, "cause_support": None, "agent_weights": None, "K": None, "benign_causes_assessed": None,
            "witness_gate": None, "dominant_benign_causes": ["normal_forwarding"], "debate_requested": False}


def arbitrate(verified, gate, policy):
    """Accept verifier outputs keyed by dispatched role, never raw LLM reports."""
    supports = {cause: 0.0 for cause in CAUSE_BY_ROLE.values()}
    weights, terms = {}, []
    for role, cause in CAUSE_BY_ROLE.items():
        report = verified.get(role)
        active = report is not None and report["assessed"] and not report["abstain"]
        verification, coverage, confidence, score = (
            (report["verification"], report["coverage"], report["confidence"], report["score"])
            if active else (0, 0, 0, 0)
        )
        weights[role] = confidence * verification * coverage
        supports[cause] = weights[role] * score
        terms.append(verification * coverage)
    evidence_support = sum(terms) / len(CAUSE_BY_ROLE)
    benign = ("link", "congestion", "mobility")
    assessed = all(verified.get(role, {}).get("assessed", False)
                   and not verified[role]["abstain"] and verified[role]["coverage"] >= policy["kappa_min"]
                   for role in benign)
    leading = max(supports[role] for role in benign)
    diagnosis, reason = "insufficient_evidence", "Unresolved cause or accusation gate"
    if evidence_support < policy["K_min"]:
        reason = "Insufficient verified evidence support"
    elif supports["malicious"] >= policy["theta_high"] and assessed and leading < policy["theta_benign"] and gate["passed"]:
        diagnosis, reason = "malicious", "All accusation conditions passed under the window-count proxy"
    elif leading >= policy["theta_benign"]:
        diagnosis, reason = "benign", "A verified benign explanation reaches its support threshold"
    gap = abs(supports["malicious"] - leading)
    return {"diagnosis": diagnosis, "execution_status": "completed", "justification": reason,
            "cause_support": supports, "agent_weights": weights, "K": evidence_support,
            "benign_causes_assessed": assessed, "witness_gate": gate,
            "dominant_benign_causes": [role for role in benign if supports[role] == leading] if diagnosis == "benign" else [],
            "debate_requested": gap < policy["debate_margin"]}


def diagnose_reports(case, reports, policy):
    if set(reports) - set(CAUSE_BY_ROLE):
        raise ValueError("Unknown dispatched specialist role")
    verified = {role: verify_report(case, role, report, policy) for role, report in reports.items()}
    decision = arbitrate(verified, witness_gate(case, policy), policy)
    if case.status == "invalid_input":
        decision.update(diagnosis=None, execution_status="invalid_input", debate_requested=False)
    return {"case_id": case.case_id, "split": case.split, "verified_reports": verified, "decision": decision}
