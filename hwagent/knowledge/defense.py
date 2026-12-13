"""L1/L2 hallucination-defense seeds.

A model proposal is never trusted: every claim is checked against the knowledge
base / board model. Unknown rule ids, non-executable rules, unknown LCSC ids and
illegal nets are rejected.
"""
from __future__ import annotations

import re

from .loader import executable_rules, get_evidence

LCSC_RE = re.compile(r"^C\d{3,}$")


def validate_proposal(proposal: dict, rules: list, board=None, known_lcsc=None) -> list:
    """Return a list of rejection reasons ([] means accepted)."""
    errors: list = []
    ctype = proposal.get("claim_type")

    if ctype == "rule":
        rule_id = proposal.get("rule_id")
        by_id = {r.get("id"): r for r in rules}
        rule = by_id.get(rule_id)
        if rule is None:
            errors.append(f"unknown rule_id {rule_id!r} (not in knowledge base)")
        elif rule not in executable_rules(rules):
            errors.append(
                f"rule {rule_id} not executable (evidence={get_evidence(rule)}, "
                f"status={rule.get('verification_status')})"
            )

    elif ctype == "part":
        lcsc = str(proposal.get("lcsc") or "")
        if not LCSC_RE.match(lcsc):
            errors.append(f"invalid LCSC id {lcsc!r}")
        elif known_lcsc is not None and lcsc not in set(known_lcsc):
            errors.append(f"LCSC {lcsc} not found in verified part cache")

    elif ctype == "net":
        net = proposal.get("net") or {}
        members = net.get("members") or []
        if len(members) < 2:
            errors.append("illegal net: fewer than 2 pins")
        if board is not None:
            for m in members:
                ref = str(m).split(".")[0]
                if ref not in board.instances:
                    errors.append(f"unknown component in net: {ref}")
        if not net.get("name"):
            errors.append("net has no name")

    else:
        errors.append(f"unknown claim_type {ctype!r}")

    return errors
