"""interface-check engine: board model + executable rules -> findings."""
from __future__ import annotations

from .checks import run_op
from .loader import executable_rules, load_rules

SEVERITY_ORDER = {"info": 0, "warning": 1, "error": 2}


def check_board(board, rules: list, fail_on: str = "error") -> dict:
    findings: list = []
    skipped: list = []
    evaluated = 0
    ex_rules = executable_rules(rules)
    for rule in ex_rules:
        op = rule["check"]["op"]
        params = rule["check"].get("params", {}) or {}
        try:
            viols = run_op(op, board, params)
        except Exception as e:  # noqa: BLE001
            skipped.append({"rule_id": rule["id"], "reason": f"op error: {e}"})
            continue
        evaluated += 1
        for v in viols:
            findings.append({
                "rule_id": rule["id"],
                "severity": v.get("severity", rule.get("severity", "error")),
                "status": "violated",
                "scope": v.get("scope"),
                "evidence": {"level": rule.get("evidence"), "source": rule.get("source", {})},
                "explanation": v.get("explanation", ""),
                "measured": v.get("measured", {}),
                "expected": v.get("expected", {}),
                "alternatives": v.get("alternatives", []),
            })
    # non-executable rules are skipped (evidence gate in action)
    for rule in rules:
        if rule not in ex_rules:
            skipped.append({"rule_id": rule["id"], "reason": "non-executable evidence/status"})

    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warning")
    threshold = SEVERITY_ORDER.get(fail_on, 2)
    failed = any(SEVERITY_ORDER.get(f["severity"], 2) >= threshold for f in findings)

    summary = {
        "rules_loaded": len(rules),
        "executable": len(ex_rules),
        "evaluated": evaluated,
        "violations": len(findings),
        "skipped": len(skipped),
        "errors": errors,
        "warnings": warnings,
        "pass": not failed,
    }
    return {"summary": summary, "findings": findings, "skipped": skipped}


def check_path(board, rules_paths, fail_on: str = "error") -> dict:
    rules = load_rules(rules_paths)
    result = check_board(board, rules, fail_on=fail_on)
    result["rules_source"] = [str(p) for p in rules_paths]
    return result
