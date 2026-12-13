"""Place components and assign pad nets; validate the resulting PCB source."""
from __future__ import annotations

import json
from pathlib import Path

from ..eda.base import EdaError
from .emit import emit_place_js


def _pcb_file(eda) -> Path | None:
    files = sorted((eda.folder / "pcb").glob("*.epcb2"))
    return files[0] if files else None


# This editor version materialises view/preference records (PREFERENCE,
# PRIMITIVE) on save but omits some mandatory fields on them. They are
# editor-owned: the writer never creates these record types. Schema defects
# confined to them are not design-data errors, so they must not fail the gate.
_EDITOR_CHROME_TYPES = frozenset({"PREFERENCE", "PRIMITIVE"})


def _format_failed(v) -> bool:
    """True when format validation reports a design-data error."""
    if not isinstance(v, dict):
        return False
    problems = v.get("problems")
    if problems:
        saw_error = False
        for p in problems:
            if not isinstance(p, dict):
                return True
            if p.get("severity") != "error":
                continue
            saw_error = True
            if (p.get("code") == "SCHEMA_REQUIRED"
                    and p.get("type") in _EDITOR_CHROME_TYPES):
                continue
            return True
        # ``ok: false`` with no error-severity problem is unexplained: fail.
        return v.get("ok") is False and not saw_error
    if v.get("ok") is False or v.get("errors"):
        return True
    summary = v.get("summary")
    if isinstance(summary, dict) and summary.get("error"):
        return True
    return False


def _expected_pin_nets(board_doc: dict) -> dict[str, str]:
    expected: dict[str, str] = {}
    for net, members in (board_doc.get("nets") or {}).items():
        for member in members:
            expected[str(member)] = net
    return expected


def _check_pad_nets(board_doc: dict, pads: list) -> None:
    """Fail closed unless every netted board pin landed on its PCB pad."""
    expected = _expected_pin_nets(board_doc)
    got: dict[str, str] = {}
    for pad in pads or []:
        got[f"{pad.get('ref')}.{pad.get('pin')}"] = pad.get("net")
    missing = sorted(m for m in expected if m not in got)
    wrong = sorted(m for m in expected
                   if m in got and got[m] != expected[m])
    if missing or wrong:
        detail = []
        if missing:
            detail.append("未赋网 " + ", ".join(missing[:5]))
        if wrong:
            detail.append("网络不符 " + ", ".join(
                f"{m}:{got[m]}!={expected[m]}" for m in wrong[:5]))
        raise EdaError("PCB 焊盘网络缺失: " + "; ".join(detail))


def write_pcb(adapter, eda, board_doc: dict, placements: dict,
              runtime_parts: dict) -> dict:
    out = adapter.invoke(eda.session,
                         emit_place_js(board_doc, placements, runtime_parts),
                         timeout_ms=300_000)
    if out.get("errors"):
        raise EdaError("PCB 写入错误: " + "; ".join(out["errors"][:5]))
    if out.get("components", 0) != len(board_doc["instances"]):
        raise EdaError(f"PCB 器件数不符: {out.get('components')} != "
                       f"{len(board_doc['instances'])}")
    _check_pad_nets(board_doc, out.get("pads") or [])
    path = _pcb_file(eda)
    if path is not None:
        v = adapter.format_validate(path)
        if _format_failed(v):
            raise EdaError(f"PCB 格式校验失败: {json.dumps(v, ensure_ascii=False)[:300]}")
    return out
