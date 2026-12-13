"""Constraint ledger (design §5.1): load, validate, build, lock enforcement."""
from __future__ import annotations

from pathlib import Path

from .knowledge.loader import detect_kind, load_file, validate_doc


def load_ledger(path: str | Path) -> dict:
    doc = load_file(path)
    if detect_kind(doc) != "ledger":
        doc = {"constraints": doc.get("constraints", doc if isinstance(doc, list) else [])}
    doc.setdefault("constraints", [])
    return doc


def validate_ledger(doc: dict) -> bool:
    return validate_doc(doc, "ledger")


def locked_constraints(doc: dict) -> list:
    return [c for c in doc.get("constraints", []) if c.get("locked")]


def _is_conflict(locked_value, requested_value) -> bool:
    """A requested value conflicts when any key it states differs from the locked value."""
    if isinstance(locked_value, dict) and isinstance(requested_value, dict):
        return any(
            key in locked_value and locked_value[key] != value
            for key, value in requested_value.items()
        )
    return locked_value != requested_value


_DEFAULT_MARKERS = {
    "board_outline": ("未给出板框尺寸",),
    "layer_count": ("未指定 PCB 层数", "默认 2 层"),
    "cost_limit": ("未给出成本上限",),
}


def _provenance(spec_doc: dict, ctype: str) -> tuple[str, str]:
    """Where a locked/default value came from: user, planner default, or LLM."""
    for a in spec_doc.get("assumptions") or []:
        text = a.get("text") if isinstance(a, dict) else str(a)
        if text and any(m in text for m in _DEFAULT_MARKERS.get(ctype, ())):
            return "derived", f"默认假设：{text}"
    if (spec_doc.get("provenance") or {}).get("planner") == "llm":
        return "derived", "LLM 提案（已校验）"
    return "user", "用户构想指定"


def build_ledger(spec_doc: dict, board_doc: dict) -> dict:
    spec = spec_doc.get("spec") or {}
    dims = spec.get("dimensions") or {}
    w, h = (dims.get("max_mm") or [50, 40])[:2]
    layers = int(dims.get("layers", 2))
    cost = (spec.get("cost") or {}).get("cny_max")
    outline_source, outline_origin = _provenance(spec_doc, "board_outline")
    layer_source, layer_origin = _provenance(spec_doc, "layer_count")
    constraints = [
        {"id": "CONST-BOARD-001", "type": "board_outline",
         "value": {"width_mm": w, "height_mm": h, "shape": "rect"},
         "locked": True, "source": outline_source, "origin": outline_origin},
        {"id": "CONST-LAYER-001", "type": "layer_count",
         "value": {"layers": layers}, "locked": True, "source": layer_source,
         "origin": layer_origin},
    ]
    if cost is not None:
        cost_source, cost_origin = _provenance(spec_doc, "cost_limit")
        constraints.append({
            "id": "CONST-COST-001", "type": "cost_limit",
            "value": {"cny": float(cost)}, "locked": False,
            "source": cost_source, "origin": cost_origin})
    for ref, inst in sorted((board_doc.get("instances") or {}).items()):
        if inst.get("lcsc"):
            constraints.append({
                "id": f"CONST-SEL-{ref}", "type": "component_selection",
                "value": {"ref": ref, "lcsc": inst["lcsc"]},
                "locked": False, "source": "derived",
                "origin": "确定性选型"})
    for net in ("+5V", "GND"):
        if net in (board_doc.get("nets") or {}):
            width = 0.8 if net in ("+5V", "GND") else 0.25
            constraints.append({
                "id": f"CONST-NET-{net}", "type": "net_rule",
                "value": {"net": net, "width_mm": width},
                "locked": False, "source": "knowledge",
                "origin": "电源/地线宽规则"})
    return {"schema_version": 1, "kind": "ledger", "constraints": constraints}


def check_locked(ledger_doc: dict, delta: list[dict]) -> list[dict]:
    conflicts: list[dict] = []
    locked = locked_constraints(ledger_doc)
    for change in delta:
        cid = change.get("id")
        ctype = change.get("type")
        if cid is not None:
            targets = [c for c in locked if c.get("id") == cid]
        else:
            targets = [c for c in locked if c.get("type") == ctype]
        for con in targets:
            if _is_conflict(con.get("value"), change.get("value")):
                conflicts.append({"constraint_id": con["id"],
                                  "constraint_type": con.get("type"),
                                  "locked_value": con.get("value"),
                                  "requested": change.get("value")})
    return conflicts
