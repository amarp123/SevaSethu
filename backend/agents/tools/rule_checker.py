"""
SetuAI v2 — Rule Checker Tool
Deterministic tool invoked BY the Validation Agent via Gemini function calling.
Handles numeric and categorical eligibility checks against structured scheme data.
"""

from typing import Any
from loguru import logger


def check_rule(
    field: str,
    operator: str,
    threshold: Any,
    citizen_value: Any,
) -> dict:
    """
    Perform a deterministic eligibility rule check.

    This function is registered as a Gemini function-calling tool.
    The Validation Agent calls it mid-generation when it needs to verify
    a numeric or categorical requirement.

    Args:
        field: The citizen field being checked (e.g. "annual_income", "age", "gender").
        operator: Comparison operator. One of:
            "gte"       → citizen_value >= threshold
            "lte"       → citizen_value <= threshold
            "gt"        → citizen_value > threshold
            "lt"        → citizen_value < threshold
            "eq"        → citizen_value == threshold
            "in_list"   → citizen_value in threshold (comma-separated string)
            "not_in_list" → citizen_value not in threshold
        threshold: The scheme's requirement value (number or string).
        citizen_value: The citizen's extracted value for this field.

    Returns:
        dict with keys:
            result: "pass" | "fail" | "needs_review"
            detail: Human-readable explanation of the check result.
            field: Echo of field name for traceability.
            operator: Echo of operator.
            threshold: Echo of threshold.
            citizen_value_used: The value that was compared.
    """
    logger.info(
        "[RuleChecker] check_rule: {} {} {} (citizen: {})",
        field, operator, threshold, citizen_value,
    )

    # Handle missing or unknown citizen value
    if citizen_value is None or str(citizen_value).strip().lower() in (
        "", "none", "null", "unknown", "n/a", "not available"
    ):
        return {
            "result": "needs_review",
            "detail": (
                f"Cannot verify '{field}': the value was not found in the citizen's "
                "documents. Manual verification required."
            ),
            "field": field,
            "operator": operator,
            "threshold": threshold,
            "citizen_value_used": citizen_value,
        }

    try:
        result, detail = _compare(operator, threshold, citizen_value, field)
    except Exception as e:
        logger.warning("[RuleChecker] Comparison error for {}: {}", field, e)
        return {
            "result": "needs_review",
            "detail": f"Rule check error for '{field}': {e}. Manual verification advised.",
            "field": field,
            "operator": operator,
            "threshold": threshold,
            "citizen_value_used": citizen_value,
        }

    return {
        "result": result,
        "detail": detail,
        "field": field,
        "operator": operator,
        "threshold": threshold,
        "citizen_value_used": citizen_value,
    }


def _compare(operator: str, threshold: Any, citizen_value: Any, field: str) -> tuple[str, str]:
    """Core comparison logic. Returns (result, detail)."""
    if operator in ("gte", "lte", "gt", "lt"):
        cv = _to_number(citizen_value)
        th = _to_number(threshold)

        mapping = {
            "gte": (cv >= th, f"{field} {cv:,.0f} ≥ {th:,.0f}"),
            "lte": (cv <= th, f"{field} {cv:,.0f} ≤ {th:,.0f}"),
            "gt":  (cv > th,  f"{field} {cv:,.0f} > {th:,.0f}"),
            "lt":  (cv < th,  f"{field} {cv:,.0f} < {th:,.0f}"),
        }
        passed, desc = mapping[operator]
        result = "pass" if passed else "fail"
        detail = f"[PASS] {desc}" if passed else f"[FAIL] {desc} -- requirement not met"
        return result, detail

    elif operator == "eq":
        cv_str = str(citizen_value).strip().lower()
        th_str = str(threshold).strip().lower()
        passed = cv_str == th_str
        result = "pass" if passed else "fail"
        detail = (
            f"[PASS] {field} matches '{threshold}'"
            if passed
            else f"[FAIL] {field} is '{citizen_value}', expected '{threshold}'"
        )
        return result, detail

    elif operator == "in_list":
        allowed = [x.strip().lower() for x in str(threshold).split(",")]
        cv_str = str(citizen_value).strip().lower()
        passed = cv_str in allowed
        result = "pass" if passed else "fail"
        detail = (
            f"[PASS] {field} '{citizen_value}' is in allowed list"
            if passed
            else f"[FAIL] {field} '{citizen_value}' is not in [{threshold}]"
        )
        return result, detail

    elif operator == "not_in_list":
        excluded = [x.strip().lower() for x in str(threshold).split(",")]
        cv_str = str(citizen_value).strip().lower()
        passed = cv_str not in excluded
        result = "pass" if passed else "fail"
        detail = (
            f"[PASS] {field} '{citizen_value}' is not in the excluded list"
            if passed
            else f"[FAIL] {field} '{citizen_value}' is excluded from this scheme"
        )
        return result, detail

    else:
        raise ValueError(f"Unknown operator '{operator}'. Use: gte, lte, gt, lt, eq, in_list, not_in_list")


def _to_number(value: Any) -> float:
    """Convert a value to float, stripping currency symbols and commas."""
    s = str(value).replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").strip()
    return float(s)


# ─── Gemini function-calling schema ──────────────────────────────────────────
# The Gemini SDK auto-generates this from the function signature + docstring,
# but we expose it explicitly here so validation_agent.py can reference it.

RULE_CHECKER_TOOL_SCHEMA = {
    "name": "check_rule",
    "description": (
        "Deterministically check a single eligibility requirement for a government scheme. "
        "Use this for numeric comparisons (income, age) and categorical checks (gender, caste). "
        "Do NOT use it for qualitative requirements that need reasoning — handle those directly."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "field": {
                "type": "string",
                "description": "The citizen field to check, e.g. 'annual_income', 'age', 'gender', 'caste_category'",
            },
            "operator": {
                "type": "string",
                "enum": ["gte", "lte", "gt", "lt", "eq", "in_list", "not_in_list"],
                "description": "Comparison operator",
            },
            "threshold": {
                "type": "string",
                "description": "Scheme requirement value. For in_list/not_in_list, comma-separated values.",
            },
            "citizen_value": {
                "type": "string",
                "description": "The citizen's extracted value for this field. Pass null if not available.",
            },
        },
        "required": ["field", "operator", "threshold", "citizen_value"],
    },
}
