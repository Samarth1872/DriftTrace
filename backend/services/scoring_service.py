from typing import Any

SEVERITY_WEIGHTS: dict[str, int] = {
    "High": 15,
    "Medium": 7,
    "Low": 3,
}

# Transparent rule-based severity classification table
SEVERITY_RULES: dict[str, dict[str, str]] = {
    "documented_function_not_found": {
        "severity": "High",
        "rationale": "Documented function does not exist in source code.",
    },
    "outdated_function_name": {
        "severity": "High",
        "rationale": "Documentation references a renamed or outdated function.",
    },
    "parameter_mismatch": {
        "severity": "High",
        "rationale": "Documentation lists a parameter that does not exist in code.",
    },
    "missing_required_parameter": {
        "severity": "High",
        "rationale": "A required parameter without a default value is missing from docs.",
    },
    "outdated_code_example": {
        "severity": "High",
        "rationale": "A Python code example fails static signature validation.",
    },
    "undocumented_function": {
        "severity": "Medium",
        "rationale": "Public function or method has no matching Markdown documentation.",
    },
    "missing_optional_parameter": {
        "severity": "Medium",
        "rationale": "An optional parameter with a default value is missing from docs.",
    },
    "changed_return_info": {
        "severity": "Medium",
        "rationale": "Documented return behavior conflicts with Python return statements.",
    },
    "minor_documentation_note": {
        "severity": "Low",
        "rationale": "Minor or informational documentation inconsistency.",
    },
}

SCORE_DISCLAIMER = (
    "This score is a heuristic based on automated pattern checks and is not a "
    "guarantee of documentation correctness."
)


def classify_issue_severity(rule_id: str) -> str:
    """Return the severity level ('High', 'Medium', or 'Low') for a rule ID."""
    rule = SEVERITY_RULES.get(rule_id)
    if rule:
        return rule["severity"]
    return "Low"


def calculate_freshness_score(
    issues: list[dict[str, Any]],
    *,
    has_detectable_docs: bool,
    code_functions_count: int = 0,
    documented_functions_count: int = 0,
) -> dict[str, Any]:
    """Calculate a percentage documentation freshness score from detected issues."""
    high_count = sum(1 for item in issues if item.get("severity") == "High")
    medium_count = sum(1 for item in issues if item.get("severity") == "Medium")
    low_count = sum(1 for item in issues if item.get("severity") == "Low")

    total_penalty = (
        high_count * SEVERITY_WEIGHTS["High"]
        + medium_count * SEVERITY_WEIGHTS["Medium"]
        + low_count * SEVERITY_WEIGHTS["Low"]
    )
    capacity = max(100, (code_functions_count + documented_functions_count) * 10)

    if not has_detectable_docs:
        score = 0
        status = "no_documentation"
        note = "No detectable Markdown documentation was found."
    elif len(issues) == 0:
        score = 100
        status = "no_issues_detected"
        note = "No pattern-based inconsistencies were detected."
    else:
        ratio = min(1.0, total_penalty / capacity)
        score = max(0, round((1.0 - ratio) * 100))
        status = "issues_detected"
        note = f"Calculated from {len(issues)} detected issue(s) with total penalty {total_penalty}/{capacity}."

    return {
        "score": score,
        "percentage": f"{score}%",
        "status": status,
        "note": note,
        "disclaimer": SCORE_DISCLAIMER,
        "weights": dict(SEVERITY_WEIGHTS),
        "counts": {
            "high": high_count,
            "medium": medium_count,
            "low": low_count,
            "total": len(issues),
        },
        "total_penalty": total_penalty,
        "capacity": capacity,
    }
