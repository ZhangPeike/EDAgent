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


def write_schematic(adapter, eda, board_doc: dict, runtime_parts) -> dict:
    job = layout_schematic(board_doc, runtime_parts)
    out = adapter.invoke(eda.session, emit_js(job), timeout_ms=240_000)
    atomic_write_text(eda.folder.parent / "design_map.json",
                      json.dumps(out.get("map") or [], ensure_ascii=False, indent=2))
    path = _schematic_file(eda)
    if path is not None:
        v = adapter.format_validate(path)
        if v.get("ok") is False:
            raise EdaError(f"原理图格式校验失败: {json.dumps(v, ensure_ascii=False)[:300]}")
    if not out.get("erc"):
        raise EdaError("原理图 ERC 未通过: " + ", ".join(out.get("erc_rules") or []))
    return out
