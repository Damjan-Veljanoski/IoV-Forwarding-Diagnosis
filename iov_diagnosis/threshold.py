"""Nonagentic threshold watchdog using local observed forwarding counts only."""

from fractions import Fraction
import math
import time

from .evidence import inspect_witness


METHOD = "threshold_watchdog"
LOCAL = "raw_sources.watchdog_direct_observation."
REFERENCES = [LOCAL + "packets_overheard_received", LOCAL + "packets_overheard_forwarded"]


def validate_threshold(threshold):
    if isinstance(threshold, bool) or not isinstance(threshold, (float, int)):
        raise ValueError("Threshold must be a number between zero and one")
    if not 0 <= threshold <= 1 or not math.isfinite(threshold):
        raise ValueError("Threshold must be a number between zero and one")


def classify_counts(received, forwarded, threshold):
    """Compare rational counts exactly so an equal cutoff does not flag an attack."""
    validate_threshold(threshold)
    if received <= 0 or forwarded > received:
        raise ValueError("Observed forwarding ratio is undefined")
    shortfall = Fraction(received - forwarded, received)
    return "malicious" if shortfall > Fraction(str(threshold)) else "benign"


def predict_threshold(case, threshold):
    validate_threshold(threshold)
    started = time.perf_counter()
    prediction = {
        "case_id": case.case_id, "split": case.split, "source_line": case.line_number,
        "method": METHOD, "execution_status": "completed", "diagnosis": None,
        "threshold": threshold, "score_name": "local_observed_shortfall_fraction", "score": None,
        "evidence_references": REFERENCES.copy(), "observed_counts": None,
        "agent_calls": 0, "tool_calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
    }
    if case.status == "invalid_input":
        prediction.update(execution_status="invalid_input", justification=case.error)
    else:
        witness = inspect_witness(case)
        prediction["tool_calls"] = 1
        ratio = witness["local_observed_forwarding_ratio"]
        if ratio["status"] != "available":
            prediction.update(diagnosis="insufficient_evidence", justification=ratio["status"])
        else:
            by_reference = {item["reference"]: item for item in witness["observations"]}
            received, forwarded = (by_reference[reference]["value"] for reference in REFERENCES)
            prediction["observed_counts"] = {"received": received, "forwarded": forwarded}
            prediction["score"] = float(Fraction(received - forwarded, received))
            prediction["diagnosis"] = classify_counts(received, forwarded, threshold)
            prediction["justification"] = (
                "Local observed shortfall exceeds the threshold."
                if prediction["diagnosis"] == "malicious"
                else "Local observed shortfall is at or below the threshold."
            )
    prediction["runtime_s"] = time.perf_counter() - started
    return prediction
