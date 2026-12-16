"""Place components and assign pad nets; validate the resulting PCB source."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..eda.base import EdaError
from .emit import (emit_editor_autoroute_js, emit_place_js, emit_routes_js,
                   pad_geometry, pad_shape_type)
from .router import PadInfo, RouteResult, route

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


def _net_members(netlist: dict) -> dict:
    """Accept ``{net: members}`` or a netlist document carrying ``nets``.

    ``netlist.build`` returns a document (``refs``/``nets``/``pin_map``/
    ``nc_pins``); passing that straight to the router would treat document
    keys as net names and force the fallback on every board.
    """
    nets = netlist.get("nets") if isinstance(netlist, dict) else None
    if isinstance(nets, dict):
        return nets
    return netlist if isinstance(netlist, dict) else {}


def _usb_refs(board_doc: dict) -> set[str]:
    instances = board_doc.get("instances") or {}
    return {ref for ref, inst in instances.items()
            if "usb" in str((inst or {}).get("package") or "").lower()}


def _usb_keepouts(board_doc: dict, pads: list[dict]) -> list[dict]:
    """NO_WIRES rectangles over USB-C bodies, in board mil coordinates.

    The editor router may otherwise run traces under the connector, which is a
    clearance hazard. For every instance whose package names a USB part, bound
    its pads and inset: 5 mil on x, 12 mil on y. The y inset keeps the top pad
    row (e.g. J1 y=97.4) outside the region while still covering the body.
    """
    usb_refs = _usb_refs(board_doc)
    if not usb_refs:
        return []
    points: dict[str, list[tuple[float, float]]] = {}
    for pad in pads or []:
        ref = pad.get("ref")
        if ref not in usb_refs:
            continue
        try:
            points.setdefault(ref, []).append(
                (float(pad["x"]), float(pad["y"])))
        except (KeyError, TypeError, ValueError):
            continue
    # Mirror the revision path: a USB connector with no pad geometry would
    # silently ship without a body keepout, so fail closed instead.
    missing = sorted(usb_refs - set(points))
    if missing:
        raise EdaError(
            "USB 连接器焊盘数据缺失（" + ", ".join(missing)
            + "），无法生成本体禁布区")
    keepouts: list[dict] = []
    for ref in sorted(points):
        xs = [p[0] for p in points[ref]]
        ys = [p[1] for p in points[ref]]
        x0, x1 = min(xs) + 5, max(xs) - 5
        y0, y1 = min(ys) + 12, max(ys) - 12
        if x1 > x0 and y1 > y0:
            keepouts.append({"ref": ref, "x0": x0, "x1": x1,
                             "y0": y0, "y1": y1})
    return keepouts


# Narrow gaps (e.g. USB-C shell-to-VBUS = 7.9 mil) are narrower than a track
# plus clearance. The editor router models RECT pads but ignores POLYGON shell
# pads, so it squeezes a 32 mil power trace through the GND shell gap. Block a
# GND-to-signal gap with an exact keepout (inset 0). Pads stay reachable from
# outside the row; the router just cannot cut through the shell pad.
_GAP_MAX_MIL = 30.0


def _usb_gap_keepouts(board_doc: dict, pads: list[dict]) -> list[dict]:
    usb_refs = _usb_refs(board_doc)
    if not usb_refs:
        return []
    by_ref: dict[str, list[dict]] = {}
    for pad in pads or []:
        ref = pad.get("ref")
        if ref not in usb_refs:
            continue
        try:
            x = float(pad["x"])
            y = float(pad["y"])
            w = float(pad["w"])
            h = float(pad["h"])
        except (KeyError, TypeError, ValueError):
            continue
        if w <= 0 or h <= 0:
            continue
        by_ref.setdefault(ref, []).append(
            {"x": x, "y": y, "x0": x - w / 2, "x1": x + w / 2,
             "y0": y - h / 2, "y1": y + h / 2,
             "net": pad.get("net")})
    keepouts: list[dict] = []
    for ref in sorted(by_ref):
        rows: list[list[dict]] = []
        for pad in sorted(by_ref[ref], key=lambda p: (p["y"], p["x"])):
            for row in rows:
                # Same row when the vertical intervals overlap.
                if (min(pad["y1"], row[0]["y1"])
                        > max(pad["y0"], row[0]["y0"])):
                    row.append(pad)
                    break
            else:
                rows.append([pad])
        for row in rows:
            row.sort(key=lambda p: p["x"])
            for prev, cur in zip(row, row[1:]):
                left, right = prev["x1"], cur["x0"]
                gap = right - left
                # The editor router ignores POLYGON shell pads and will cut a
                # 32 mil trace through the shell/GND-to-signal gap. RECT pads
                # are handled correctly, so only wall off a gap that has a
                # GND side and a different-net side; walling every fine-pitch
                # gap also strands CC1/CC2.
                gnd_side = (prev.get("net") == "GND") != (cur.get("net") == "GND")
                if gnd_side and 0 < gap < _GAP_MAX_MIL:
                    keepouts.append({
                        "ref": ref, "x0": left, "x1": right,
                        "y0": min(prev["y0"], cur["y0"]),
                        "y1": max(prev["y1"], cur["y1"]), "inset": 0})
    return keepouts


def _routing_profile(board_doc: dict) -> dict:
    """Fine-pitch profile for LQFP/QFP boards (0.5 mm pitch)."""
    for inst in (board_doc.get("instances") or {}).values():
        pkg = str(inst.get("package") or "").upper()
        if pkg.startswith("LQFP") or pkg.startswith("QFP"):
            # 0.5 mm pitch: the grid A* is pathologically slow and the editor
            # autorouter is the effective tool, so go editor-first and record it.
            return {"step": 10, "clearance": 6.0, "fine_pitch": True}
    return {"step": 10, "clearance": 6.0}


def route_and_emit(adapter, eda, board_doc: dict, pads: list[dict],
                   netlist: dict, allow_editor_fallback: bool = True) -> dict:
    pinfos = [PadInfo(p["ref"], p["pin"], p["x"], p["y"], p["w"], p["h"],
                      p["net"], p.get("layer", 1)) for p in pads]
    prof = _routing_profile(board_doc)
    if prof.get("fine_pitch"):
        # Editor-first for 0.5 mm pitch (see _routing_profile).
        result = RouteResult()
    else:
        result = route(board_doc, pinfos, _net_members(netlist),
                       step=prof["step"], clearance=prof["clearance"],
                       max_route_half=prof.get("max_route_half", 16.0))
    own_tracks = len(result.tracks)
    own_vias = len(result.vias)
    rats: list[str] = []
    used_fallback = False
    if (result.unrouted or prof.get("fine_pitch")) and allow_editor_fallback:
        keepouts = _usb_keepouts(board_doc, pads) + _usb_gap_keepouts(
            board_doc, pads)
        out = adapter.invoke(
            eda.session, emit_editor_autoroute_js(board_doc, keepouts),
            timeout_ms=300_000)
        # A keepout that failed to create would leave the connector
        # unprotected, so the fallback must fail closed rather than route on.
        if out.get("errors"):
            raise EdaError("USB 禁布区创建失败: "
                           + "; ".join(str(e) for e in out["errors"][:5]))
        # The fallback is an asynchronous editor job. A job that failed or
        # never reached ``completed`` wrote no geometry, so ratlines are the
        # only copper truth: fail instead of shipping an unrouted board.
        state = out.get("state")
        error = out.get("error")
        if error:
            raise EdaError(f"编辑器自动布线失败: {error}")
        if state != "completed":
            raise EdaError(f"编辑器自动布线未完成: state={state}")
        rats = out.get("rats") or []
        used_fallback = True
        result.used_editor_fallback = True
        # A successful fallback supersedes own-router failures. If ratlines
        # remain, keep them visible together with the nets we already knew
        # were unrouted: never hide an unrouted net.
        result.unrouted = ([] if not rats
                           else sorted(set(result.unrouted) | set(rats)))
    else:
        out = adapter.invoke(eda.session, emit_routes_js(result, board_doc),
                             timeout_ms=300_000)
        errors = out.get("errors") or []
        if errors:
            raise EdaError("走线写入错误: " + "; ".join(errors[:5]))
        rats = out.get("rats") or []
        result.unrouted = sorted(set(result.unrouted) | set(rats))
    # The editor fallback ran with ``existingPrimitiveMode: REMOVE`` and emits
    # its own geometry, so the own-router counts are not the final copper.
    # Report 0/0 unless we actually wrote our own routes, and always expose
    # the own-router counts separately.
    if used_fallback:
        tracks = vias = 0
    else:
        tracks, vias = own_tracks, own_vias
    return {"tracks": tracks, "vias": vias,
            "own_tracks": own_tracks, "own_vias": own_vias,
            "rats": rats, "unrouted": result.unrouted,
            "used_editor_fallback": used_fallback}
