"""Numeric checks shared by the structural audit and runtime evidence tools."""

import math


def validate_numeric(value, rule):
    if value is None:
        return  # Explicit unavailability is represented separately by the caller.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{rule['path']} is not finite numeric evidence")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{rule['path']} is not finite numeric evidence")
    if rule["kind"] == "integer" and not isinstance(value, int):
        raise ValueError(f"{rule['path']} is not an integer")
    if "minimum" in rule and value < rule["minimum"]:
        raise ValueError(f"{rule['path']} is below its physical minimum")
    if "maximum" in rule and value > rule["maximum"]:
        raise ValueError(f"{rule['path']} is above its physical maximum")
