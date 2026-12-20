"""Strict validation for NEW or LIVE records.

Historical training data may be imputed inside training folds. New and live
records may not: any missing or invalid mandatory academic input gives
NOT_SCORED with a readable reason, and nothing is invented.
"""
import math

import pandas as pd

from .schema import (
    ALLOWED_LEVELS, ALLOWED_PROGRAMMES, ANNUAL_AVG_TOLERANCE, BASE_NUMERIC_FEATURES,
    COUNT_FIELDS, MAX_CREDITS, MAX_REGISTERED_MODULES, PERCENT_FIELDS,
)

LABELS = {
    "programme": "programme", "level": "level",
    "semester_1_avg": "semester 1 average", "semester_2_avg": "semester 2 average",
    "annual_avg": "annual average", "registered_modules": "registered modules",
    "passed_modules": "passed modules", "failed_modules": "failed modules",
    "registered_credits": "registered credits", "earned_credits": "earned credits",
    "attendance": "attendance", "core_modules_failed": "core modules failed",
    "reassessment_modules": "reassessment modules", "previous_repeats": "previous repeats",
}


def _num(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return "invalid"
    if math.isnan(f):
        return None
    if math.isinf(f):
        return "invalid"
    return f


def validate_record(record: dict) -> list[str]:
    """Return a list of reasons why ``record`` cannot be scored (empty = valid)."""
    reasons = []
    programme = record.get("programme")
    if programme is None or (isinstance(programme, float) and math.isnan(programme)) or str(programme).strip() == "":
        reasons.append("Missing programme.")
    elif programme not in ALLOWED_PROGRAMMES:
        reasons.append(f"Programme '{programme}' is not in the model's training schema.")

    values = {}
    for field in BASE_NUMERIC_FEATURES:
        v = _num(record.get(field))
        if v is None:
            reasons.append(f"Missing {LABELS[field]}.")
        elif v == "invalid":
            reasons.append(f"{LABELS[field].capitalize()} is not a valid number.")
        else:
            values[field] = v

    if "level" in values and (values["level"] != int(values["level"])
                              or int(values["level"]) not in ALLOWED_LEVELS):
        reasons.append(f"Level must be one of {ALLOWED_LEVELS}.")
    for f in PERCENT_FIELDS:
        if f in values and not 0 <= values[f] <= 100:
            reasons.append(f"{LABELS[f].capitalize()} must be between 0 and 100.")
    for f in COUNT_FIELDS:
        if f in values and (values[f] < 0 or values[f] != int(values[f])):
            reasons.append(f"{LABELS[f].capitalize()} must be a whole number of 0 or more.")

    g = values.get
    if all(k in values for k in ("registered_modules", "passed_modules", "failed_modules")):
        if g("registered_modules") == 0 or g("registered_modules") > MAX_REGISTERED_MODULES:
            reasons.append(f"Registered modules must be between 1 and {MAX_REGISTERED_MODULES}.")
        if g("passed_modules") + g("failed_modules") != g("registered_modules"):
            reasons.append("Passed plus failed modules does not equal registered modules.")
    if all(k in values for k in ("registered_credits", "earned_credits")):
        if g("registered_credits") == 0 or g("registered_credits") > MAX_CREDITS:
            reasons.append(f"Registered credits must be between 1 and {MAX_CREDITS}.")
        if g("earned_credits") > g("registered_credits"):
            reasons.append("Earned credits exceed registered credits.")
    if all(k in values for k in ("core_modules_failed", "failed_modules")):
        if g("core_modules_failed") > g("failed_modules"):
            reasons.append("Core modules failed exceeds failed modules.")
    if all(k in values for k in ("reassessment_modules", "registered_modules")):
        if g("reassessment_modules") > g("registered_modules"):
            reasons.append("Reassessment modules exceed registered modules.")
    if all(k in values for k in ("semester_1_avg", "semester_2_avg", "annual_avg")):
        mean = (g("semester_1_avg") + g("semester_2_avg")) / 2
        if abs(mean - g("annual_avg")) > ANNUAL_AVG_TOLERANCE:
            reasons.append("Annual average is inconsistent with the two semester averages.")
    return reasons


def validate_frame(df: pd.DataFrame) -> pd.Series:
    """Validate each row; returns a Series of reason lists aligned to ``df``."""
    return df.apply(lambda r: validate_record(r.to_dict()), axis=1)
