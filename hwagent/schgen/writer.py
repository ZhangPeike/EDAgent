"""Write the schematic, persist the pin/primitive map, and gate on ERC."""
from __future__ import annotations

import json
from pathlib import Path

from ..eda.base import EdaError
from ..fsutil import atomic_write_text
from .emit import emit_js
from .layout import layout_schematic


def _schematic_file(eda) -> Path | None:
    page = (eda.schematic.get("page") or {}).get("name")
    name = eda.schematic.get("name")
    if name and page:
        precise = eda.folder / "sch" / name / f"{page}.esch2"
        if precise.is_file():
            return precise
    if page:
        for p in (eda.folder / "sch").rglob(f"{page}.esch2"):
            return p
    return None


def _format_failed(v) -> bool:
    """True when format validation reports an actual error.

    The CLI returns ``problems`` for warnings/info even when ``ok`` is true
    (e.g. COMPANION_MISSING on a scaffolded sheet), so only ``ok: false``,
    top-level ``errors``, ``summary.error`` or an error-severity problem fail
    the gate.
    """
    if not isinstance(v, dict):
        # Match the PCB gate: an unreadable verdict is not a pass.
        return True
    if v.get("ok") is False:
        return True
    if v.get("errors"):
        return True
    summary = v.get("summary")
    if isinstance(summary, dict) and summary.get("error"):
        return True
    for p in v.get("problems") or []:
        if not isinstance(p, dict):
            return True
        if p.get("severity") == "error":
            return True
    return False


def write_schematic(adapter, eda, board_doc: dict, runtime_parts) -> dict:
    job = layout_schematic(board_doc, runtime_parts)
    out = adapter.invoke(eda.session, emit_js(job), timeout_ms=240_000)
    errors = out.get("errors") or []
    if errors:
        raise EdaError(
            "原理图生成失败: " + "; ".join(str(e) for e in errors[:5]))
    placed_ok = out.get("placed_ok")
    if placed_ok is None:
        placed_ok = sum(1 for p in (out.get("placed") or []) if p.get("ok"))
    expected = len(board_doc.get("instances") or {})
    if placed_ok != expected:
        raise EdaError(f"原理图放置不完整: 成功 {placed_ok}/{expected}")
    path = _schematic_file(eda)
    if path is not None:
        v = adapter.format_validate(path)
        if _format_failed(v):
            raise EdaError(f"原理图格式校验失败: {json.dumps(v, ensure_ascii=False)[:300]}")
    if not out.get("erc"):
        raise EdaError("原理图 ERC 未通过: " + ", ".join(out.get("erc_rules") or []))
    # Only persist the pin/primitive map after every gate has passed.
    atomic_write_text(eda.folder.parent / "design_map.json",
                      json.dumps(out.get("map") or [], ensure_ascii=False, indent=2))
    return out
