"""Place components and assign pad nets; validate the resulting PCB source."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..eda.base import EdaError
from .emit import emit_place_js, pad_geometry, pad_shape_type

_COMPONENT_RECORD = re.compile(r'"type"\s*:\s*"COMPONENT"')


def _pcb_file(eda) -> Path | None:
    """Prefer the PCB named in the project metadata over the first glob hit."""
    pcb_dir = eda.folder / "pcb"
    pcb = getattr(eda, "pcb", None)
    name = pcb.get("name") if isinstance(pcb, dict) else None
    if name:
        named = pcb_dir / f"{name}.epcb2"
        if named.is_file():
            return named
    files = sorted(pcb_dir.glob("*.epcb2"))
    return files[0] if files else None


def _file_stamp(path: Path | None):
    if path is None or not path.is_file():
        return None
    st = path.stat()
    return (st.st_mtime_ns, st.st_size)


# This editor version materialises view/preference records (PREFERENCE,
# PRIMITIVE) on save but omits some mandatory fields on them. They are
# editor-owned: the writer never creates these record types. Schema defects
# confined to them are not design-data errors, so they must not fail the gate.
_EDITOR_CHROME_TYPES = frozenset({"PREFERENCE", "PRIMITIVE"})


def _format_failed(v) -> bool:
    """True when format validation reports a design-data error.

    A non-dict payload fails closed. Top-level ``errors`` and
    ``summary.error`` are checked even when ``problems`` is non-empty; the
    editor-only chrome exception applies solely to ``SCHEMA_REQUIRED`` on
    ``PREFERENCE``/``PRIMITIVE`` view records.
    """
    if not isinstance(v, dict):
        return True
    if v.get("errors"):
        return True
    summary = v.get("summary")
    summary_error = 0
    if isinstance(summary, dict):
        summary_error = summary.get("error") or 0
        if not isinstance(summary_error, (int, float)):
            return True
    problems = v.get("problems")
    if problems:
        error_count = 0
        for p in problems:
            if not isinstance(p, dict):
                return True
            if p.get("severity") != "error":
                continue
            error_count += 1
            if (p.get("code") == "SCHEMA_REQUIRED"
                    and p.get("type") in _EDITOR_CHROME_TYPES):
                continue
            return True
        # ``summary.error`` may count more errors than the classified
        # problems: those hidden ones are unexplained and fail the gate.
        if summary_error > error_count:
            return True
        # ``ok: false`` with only chrome errors is the known editor noise; an
        # otherwise unexplained ``ok: false`` still fails.
        return v.get("ok") is False and not error_count
    if summary_error:
        return True
    return v.get("ok") is False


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


def _apply_pad_geometry(pads: list) -> list:
    """Fill ``w``/``h`` from the raw pad shape; fail closed when unknown."""
    for pad in pads:
        shape = pad.pop("shape", None)
        geom = pad_geometry(shape)
        if geom is None:
            raise EdaError(
                f"pad shape {pad_shape_type(shape)}: "
                f"{pad.get('ref')}.{pad.get('pin')}")
        pad["w"], pad["h"] = geom
    return pads


def _check_persistence(path: Path | None, before, after) -> None:
    if path is None or after is None or after == before:
        raise EdaError("PCB 未落盘")


def write_pcb(adapter, eda, board_doc: dict, placements: dict,
              runtime_parts: dict) -> dict:
    expected = len(board_doc["instances"])
    path = _pcb_file(eda)
    before = _file_stamp(path)
    out = adapter.invoke(eda.session,
                         emit_place_js(board_doc, placements, runtime_parts),
                         timeout_ms=300_000)
    if out.get("errors"):
        raise EdaError("PCB 写入错误: " + "; ".join(out["errors"][:5]))
    if out.get("components", 0) != expected:
        raise EdaError(f"PCB 器件数不符: {out.get('components')} != {expected}")
    if out.get("total_components") != expected:
        raise EdaError(f"PCB 器件残留: {out.get('total_components')} != {expected}")

    path = _pcb_file(eda)
    _check_persistence(path, before, _file_stamp(path))
    text = path.read_text(encoding="utf-8", errors="replace")
    records = len(_COMPONENT_RECORD.findall(text))
    if records < expected:
        raise EdaError(f"PCB 器件记录不足: {records} < {expected}")

    out["pads"] = _apply_pad_geometry(out.get("pads") or [])
    _check_pad_nets(board_doc, out["pads"])
    v = adapter.format_validate(path)
    if _format_failed(v):
        raise EdaError(f"PCB 格式校验失败: {json.dumps(v, ensure_ascii=False)[:300]}")
    return out
