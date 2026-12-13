"""Deterministic repair strategies; each returns a new board or None."""
from __future__ import annotations

import copy

from ..parts.selector import Selection, SelectedPart
from ..circuits.base import PartReq


def repair_decoupling(board_doc: dict, findings: list[dict]) -> dict | None:
    needs = {f["scope"] for f in findings
             if f["rule_id"] in ("DEC-001", "DEC-003")}
    if not needs:
        return None
    caps = [ref for ref, inst in board_doc.get("instances", {}).items()
            if inst.get("kind") == "cap"
            and "100n" in str(inst.get("value", "")).lower()]
    if not caps:
        return None
    board = copy.deepcopy(board_doc)
    used = {p.get("for") for p in board.get("peripherals", [])
            if p.get("kind") == "decoupling"}
    target = caps[0]
    for ic in sorted(needs - used):
        board.setdefault("peripherals", []).append({
            "kind": "decoupling", "for": ic, "value": "100nF",
            "net": "+5V", "distance_mm": 2.0, "source_ref": target})
        used.add(ic)
    return board


def repair_cost(selection: Selection, limit_cny: float) -> Selection | None:
    """Swap the most expensive part to a cheaper same-kind alternative."""
    changed = False
    new_parts = dict(selection.parts)
    for ref, sel in sorted(selection.parts.items(),
                           key=lambda kv: -kv[1].part.get("price_cny", 0)):
        current = sel.part.get("price_cny", 0)
        cheaper = [a for a in sel.alternatives
                   if a.get("price_cny") is not None and a.get("value")
                   and a["price_cny"] < current]
        if cheaper:
            best = sorted(cheaper, key=lambda p: (p["price_cny"], p["lcsc"]))[0]
            new_parts[ref] = SelectedPart(sel.req, best, sel.alternatives)
            changed = True
            if sum(s.part["price_cny"] for s in new_parts.values()) <= limit_cny:
                break
    return Selection(new_parts, selection.warnings) if changed else None
