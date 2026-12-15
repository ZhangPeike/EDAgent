"""Place symbols on a deterministic grid; connectivity is drawn as stubs + labels."""
from __future__ import annotations

from ..eda.base import EdaError

KIND_ORDER = {"mcu": 0, "crystal": 1, "connector": 2, "ic": 3, "mosfet": 4,
              "switch": 5, "resistor": 6, "cap": 7, "led": 8, "testpoint": 9}
# LQFP48 MCU symbol is wide: reserve two horizontal grid cells.
MCU_SPAN = 2

# A4 landscape source coordinates are roughly 1169 x 827 (10 mil units);
# stay well inside the sheet so DRC does not report OBJECTOUTSIDESHEET.
COLS = 4
ROWS = 4
# 4 columns x 4 rows is the largest grid the A4 sheet can hold with margins.
SLOTS = COLS * ROWS
X0, Y0 = 140, 650
DX, DY = 250, 180


def _field(part, name: str):
    """Read one field from a RuntimePart dataclass or a plain dict."""
    if part is None:
        return None
    if isinstance(part, dict):
        return part.get(name)
    return getattr(part, name, None)


def layout_schematic(board_doc: dict, runtime_parts) -> dict:
    instances = board_doc.get("instances") or {}
    refs = sorted(instances, key=lambda r: (KIND_ORDER.get(
        instances[r].get("kind"), 9), r))
    slots_used = sum(MCU_SPAN if instances[r].get("kind") == "mcu" else 1
                     for r in refs)
    if slots_used > SLOTS:
        raise EdaError(
            f"原理图需要 {slots_used} 个槽位，超出单页 A4 的 {SLOTS} 个槽位")
    parts = []
    slot = 0
    for ref in refs:
        inst = instances[ref]
        lcsc = inst.get("lcsc")
        rp = None
        if lcsc is not None:
            try:
                rp = runtime_parts[lcsc]
            except (KeyError, TypeError):
                raise EdaError(
                    f"{ref}: 运行时料号库缺少 LCSC {lcsc}，无法放置符号") from None
        lib = _field(rp, "library_uuid") or ""
        sym = _field(rp, "symbol_name") or inst.get("value") or ref
        span = MCU_SPAN if inst.get("kind") == "mcu" else 1
        col = slot % COLS
        row = slot // COLS
        parts.append({
            "ref": ref,
            "lcsc": lcsc,
            "libraryUuid": lib,
            "symbolName": sym,
            "x": X0 + col * DX + (_field(rp, "align_x") or 0),
            "y": Y0 - row * DY + (_field(rp, "align_y") or 0),
            "rotation": 0,
            "designator": ref,
            "span": span,
        })
        slot += span
    return {
        "parts": parts,
        "nets": board_doc.get("nets") or {},
        "nc": list(board_doc.get("nc_pins") or []),
    }
