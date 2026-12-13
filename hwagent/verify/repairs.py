"""Deterministic repair strategies; each returns a new board or None."""
from __future__ import annotations

import copy

from ..knowledge.checks import _parse_cap_nF
from ..parts.selector import Selection, SelectedPart


def _cap_nF(inst: dict):
    if "value_nF" in inst:
        return _parse_cap_nF(inst.get("value_nF"))
    return _parse_cap_nF(inst.get("value"))


def _pins_on(board_doc: dict, net: str, ref: str) -> set[str]:
    pins = set()
    for member in (board_doc.get("nets") or {}).get(net, []) or []:
        member_ref, _, pin = member.partition(".")
        if member_ref == ref and pin:
            pins.add(pin)
    return pins


def _cap_on_rail(board_doc: dict, ref: str, rail: str, gnd: str) -> bool:
    """True when ``ref`` has one pin on ``rail`` and another on ``gnd``."""
    rail_pins = _pins_on(board_doc, rail, ref)
    gnd_pins = _pins_on(board_doc, gnd, ref)
    return any(r != g for r in rail_pins for g in gnd_pins)


def _target_rail(board_doc: dict, ic: str) -> str | None:
    """The physical rail a decoupling cap for ``ic`` must sit on."""
    nets = board_doc.get("nets") or {}
    inst = (board_doc.get("instances") or {}).get(ic) or {}
    rail = inst.get("rail")
    if rail in nets:
        return rail
    for p in board_doc.get("peripherals") or []:
        if (isinstance(p, dict) and p.get("kind") == "decoupling"
                and p.get("for") == ic and p.get("net") in nets):
            return p["net"]
    for r in (board_doc.get("supply") or {}).get("rails") or []:
        name = r.get("name") if isinstance(r, dict) else None
        if name in nets:
            return name
    return "+5V" if "+5V" in nets else None


def repair_decoupling(board_doc: dict, findings: list[dict]) -> dict | None:
    needs = {f["scope"] for f in findings
             if f["rule_id"] in ("DEC-001", "DEC-003")}
    if not needs:
        return None
    gnd = "GND"
    if gnd not in (board_doc.get("nets") or {}):
        return None
    board = copy.deepcopy(board_doc)
    existing = [p for p in board.get("peripherals") or [] if isinstance(p, dict)]
    used = {p.get("for") for p in existing if p.get("kind") == "decoupling"}
    # Never reuse a cap already credited to another IC; never reuse one we pick
    # twice within this repair either.
    credited = {p.get("source_ref") for p in existing if p.get("source_ref")}
    for ic in sorted(needs - used):
        rail = _target_rail(board, ic)
        if rail is None:
            return None
        candidates = sorted(
            ref for ref, inst in (board.get("instances") or {}).items()
            if isinstance(inst, dict) and inst.get("kind") == "cap"
            and ref not in credited
            and (_cap_nF(inst) or 0) >= 100.0
            and _cap_on_rail(board, ref, rail, gnd))
        if not candidates:
            return None
        target = candidates[0]
        board.setdefault("peripherals", []).append({
            "kind": "decoupling", "for": ic, "value": "100nF",
            "net": rail, "distance_mm": 2.0, "source_ref": target})
        credited.add(target)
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
