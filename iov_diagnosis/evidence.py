"""Project allowlisted observations into the four specialist evidence views."""

from copy import deepcopy
from fractions import Fraction
import math
from statistics import mean

from .validation import validate_numeric


CAUSE_BY_ROLE = {"link": "link", "congestion": "congestion", "mobility": "mobility", "witness": "malicious"}
ROLES = tuple(CAUSE_BY_ROLE)
REPORTS_PATH = "raw_sources.other_watchdog_query.watchdog_reports"


def lookup(payload, path):
    """Keep absent fields, null ancestors and malformed ancestors distinguishable."""
    current = payload
    for key in path.split("."):
        if current is None:
            return "null", None
        if not isinstance(current, dict):
            return "invalid", None
        if key not in current:
            return "missing", None
        current = current[key]
    return ("null", None) if current is None else ("available", current)


def series_summary(samples, heading=False):
    values = [sample["value"] for sample in samples if sample["value"] is not None]
    summary = {"sample_count": len(samples), "valid_count": len(values)}
    if not values:
        return summary
    if not heading:
        return {**summary, "mean": mean(values), "min": min(values), "max": max(values)}
    radians = [math.radians(value) for value in values]
    sine = mean(math.sin(value) for value in radians)
    cosine = mean(math.cos(value) for value in radians)
    summary["circular_mean_deg"] = (
        math.degrees(math.atan2(sine, cosine)) % 360 if math.hypot(sine, cosine) > 1e-12 else None
    )
    steps = [
        abs((right["value"] - left["value"] + 180) % 360 - 180)
        for left, right in zip(samples, samples[1:])
        if left["value"] is not None and right["value"] is not None
    ]
    summary["observed_total_heading_change_deg"] = sum(steps) if steps else None
    return summary


def observation(rule, path, state, value, start, end):
    item = {
        "reference": path,
        "status": state,
        "unit": rule["unit"],
        "provenance": rule["provenance"],
        "value": None,
    }
    if state != "available":
        return item
    try:
        if rule["kind"] != "series":
            validate_numeric(value, rule)
            item["value"] = value
            return item
        if not isinstance(value, list):
            raise ValueError("Series must be a list")
        samples = []
        previous = start
        for sample in value:
            if not isinstance(sample, dict) or "t_s" not in sample or "value" not in sample:
                raise ValueError("Series sample requires t_s and value")
            timestamp = sample["t_s"]
            if type(timestamp) is not int or not previous <= timestamp <= end:
                raise ValueError("Invalid, unsorted or out-of-window series timestamp")
            validate_numeric(sample["value"], {**rule, "kind": "number"})
            # Deliberately rebuild each sample. Unknown nested fields cannot pass through.
            samples.append({"t_s": timestamp - start, "value": sample["value"]})
            previous = timestamp
        item["value"] = samples
        item["time_basis"] = "seconds_since_window_start"
        item["summary"] = series_summary(samples, "heading_samples_deg" in path)
        if not samples:
            item["status"] = "empty"
        elif item["summary"]["valid_count"] == 0:
            item["status"] = "null"
        elif item["summary"]["valid_count"] < len(samples):
            item["status"] = "partial"
    except ValueError as error:
        item.update(status="invalid", value=None, error=str(error))
    return item


def project_evidence(payload, contract):
    """Return only rebuilt observations; retain no reference to the input payload."""
    window = payload.get("window")
    if not isinstance(window, dict):
        raise ValueError("Missing or invalid observation window")
    start, end, duration = (window.get(key) for key in ("start_s", "end_s", "duration_s"))
    if any(type(value) is not int for value in (start, end, duration)):
        raise ValueError("Window timestamps and duration must be integers")
    if duration <= 0 or end - start != duration:
        raise ValueError("Window duration disagrees with its bounds")

    observations = {role: [] for role in ROLES}
    report_state, reports = lookup(payload, REPORTS_PATH)
    monitors = {}
    identities = []
    if report_state == "available":
        if not isinstance(reports, list):
            report_state, reports = "invalid", None
        else:
            for report in reports:
                identity = report.get("watchdog_id") if isinstance(report, dict) else None
                if isinstance(identity, str) and identity:
                    monitors.setdefault(identity, f"monitor_{len(monitors) + 1}")
                    identities.append(monitors[identity])
                else:
                    identities.append(None)
    for rule in contract["fields"]:
        path = rule["path"]
        if "[]." in path:
            prefix, suffix = path.split("[].", 1)
            if prefix != REPORTS_PATH:
                raise ValueError("Unrecognized repeated evidence path in contract")
            if report_state == "available" and reports:
                for index, report in enumerate(reports):
                    state, value = lookup(report, suffix)
                    item = observation(rule, f"{prefix}[{index}].{suffix}", state, value, start, end)
                    item["monitor"] = identities[index]
                    for role in rule["roles"]:
                        observations[role].append(deepcopy(item))
            else:
                state = "empty" if report_state == "available" else report_state
                for role in rule["roles"]:
                    observations[role].append(observation(rule, path, state, None, start, end))
        else:
            state, value = lookup(payload, path)
            item = observation(rule, path, state, value, start, end)
            for role in rule["roles"]:
                observations[role].append(deepcopy(item))
    monitor_summary = {
        "reference": REPORTS_PATH,
        "status": report_state,
        "report_count": len(reports) if isinstance(reports, list) else None,
        "distinct_identified_monitors": len(monitors) if isinstance(reports, list) else None,
        "unidentified_reports": sum(identity is None for identity in identities),
        "duplicate_identified_reports": len([identity for identity in identities if identity]) - len(monitors),
    }
    return observations, monitor_summary


def observed_ratio(observations, received_reference, forwarded_reference):
    by_reference = {item["reference"]: item for item in observations}
    received = by_reference.get(received_reference, {})
    forwarded = by_reference.get(forwarded_reference, {})
    result = {"references": [received_reference, forwarded_reference], "value": None}
    if received.get("status") != "available" or forwarded.get("status") != "available":
        return {**result, "status": "unavailable"}
    if received["value"] <= 0:
        return {**result, "status": "undefined_zero_received"}
    if forwarded["value"] > received["value"]:
        return {**result, "status": "inconsistent_counts"}
    return {**result, "status": "available", "value": forwarded["value"] / received["value"]}


def shared_loss_summary(case):
    """Describe the loss to explain, using window totals available to the local watchdog."""
    observations = case.observations["witness"]
    local = "raw_sources.watchdog_direct_observation."
    references = [local + "packets_overheard_received", local + "packets_overheard_forwarded"]
    ratio = observed_ratio(observations, *references)
    shortfall = None
    if ratio["status"] == "available":
        values = {item["reference"]: item["value"] for item in observations}
        received, forwarded = (values[reference] for reference in references)
        shortfall = float(Fraction(received - forwarded, received))
    return {
        "observed_shortfall_fraction": {
            "reference": "loss_summary.observed_shortfall_fraction",
            "status": ratio["status"], "value": shortfall,
            "source_references": references, "unit": "fraction",
            "provenance": "local_watchdog_window_counts",
        },
        "loss_timing": {"status": "unavailable", "value": None},
        "affected_packets_or_types": {"status": "unavailable", "value": None},
        "interpretation": "Observed forwarding shortfall within this window. Causal attribution requires the specialist evidence.",
    }


def inspect_role(case, role):
    if role not in ROLES:
        raise ValueError(f"Unknown evidence role: {role}")
    if case.status == "invalid_input":
        return {"role": role, "cause": CAUSE_BY_ROLE[role], "status": "invalid_input", "observations": [], "error": case.error}
    observations = deepcopy(case.observations[role])
    # Duration alone cannot make a specialist's substantive evidence available.
    substantive = [item for item in observations if item["reference"] != "window.duration_s"]
    available = sum(item["status"] == "available" for item in substantive)
    partial = sum(item["status"] == "partial" for item in substantive)
    result = {
        "role": role,
        "cause": CAUSE_BY_ROLE[role],
        "status": "available" if available == len(substantive) else "partial",
        "coverage": {"available": available, "partial": partial, "present": available + partial,
                     "expected": len(substantive),
                     "fraction": (available + partial) / len(substantive) if substantive else 0.0},
        "loss_summary": shared_loss_summary(case),
        "observations": observations,
    }
    if available == 0 and partial == 0:
        result["status"] = "unavailable"
    if role == "witness":
        result["neighbor_reports"] = deepcopy(case.monitor_summary)
        local = "raw_sources.watchdog_direct_observation."
        result["local_observed_forwarding_ratio"] = observed_ratio(
            observations, local + "packets_overheard_received", local + "packets_overheard_forwarded"
        )
        report_prefixes = sorted({
            item["reference"].rsplit(".", 1)[0]
            for item in observations if "watchdog_reports[" in item["reference"]
            and "watchdog_reports[]" not in item["reference"]
        })
        result["neighbor_observed_forwarding_ratios"] = [
            observed_ratio(observations, prefix + ".packets_overheard_received", prefix + ".packets_overheard_forwarded")
            for prefix in report_prefixes
        ]
        duration = next(item["value"] for item in observations if item["reference"] == "window.duration_s")
        result["report_age_checks"] = [
            {
                "reference": item["reference"],
                "monitor": item.get("monitor"),
                "older_than_window": item["value"] > duration if item["status"] == "available" else None,
            }
            for item in observations if item["reference"].endswith(".report_age_s")
        ]
    return result


def inspect_link(case):
    return inspect_role(case, "link")


def inspect_congestion(case):
    return inspect_role(case, "congestion")


def inspect_mobility(case):
    return inspect_role(case, "mobility")


def inspect_witness(case):
    return inspect_role(case, "witness")


EVIDENCE_TOOLS = {
    "link": inspect_link,
    "congestion": inspect_congestion,
    "mobility": inspect_mobility,
    "witness": inspect_witness,
}
