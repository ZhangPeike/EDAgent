"""Editor verdicts: ERC, DRC, DFM, netlist comparison, ratlines."""
from __future__ import annotations

from .base import EdaCheckResult

CHECK_JS = r"""
const res = { erc_ok: null, erc_rules: [], erc_count: 0,
              drc_ok: null, drc_count: 0, drc_details: [], drc_groups: {},
              dfm_ok: null, dfm_error: null, rats: null, pads: null,
              parts: null, errors: [] };
try {
  const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  const sch = schs[0];
  const tab = await eda.dmt_EditorControl.openDocument(sch.page[0].uuid);
  if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
             await eda.dmt_EditorControl.activateDocument(tab); }
  const ercDetails = await eda.sch_Drc.check(true, false, true);
  res.erc_count = Array.isArray(ercDetails) ? ercDetails.length : 0;
  res.erc_rules = Array.isArray(ercDetails)
    ? [...new Set(ercDetails.map(v => v && v.rule).filter(Boolean))] : [];
  // Strict boolean mode treats warnings as failures (editor docs). Gate on
  // fatal/error only; unknown/string codes fail closed.
  const ercFatal = v => !v || typeof v === 'string' || v.type !== 'warn';
  if (Array.isArray(ercDetails)) {
    res.erc_errors = ercDetails.filter(ercFatal).length;
    res.erc_warnings = ercDetails.filter(
      v => v && typeof v === 'object' && v.type === 'warn').length;
    res.erc_ok = res.erc_errors === 0;
  } else {
    res.erc_ok = await eda.sch_Drc.check(true, false, false);
  }
} catch (e) { res.errors.push('erc: ' + String(e).slice(0, 160)); }
try {
  const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
  const pcb = pcbs[0];
  const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
  if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
             await eda.dmt_EditorControl.activateDocument(tab); }
  res.drc_ok = await eda.pcb_Drc.check(true, false, false);
  const details = await eda.pcb_Drc.check(true, false, true);
  let count = 0;
  for (const cat of (details || [])) {
    for (const grp of (cat.list || [])) {
      for (const e of (grp.list || [])) {
        count++;
        res.drc_groups[grp.name] = (res.drc_groups[grp.name] || 0) + 1;
        if (res.drc_details.length < 40) res.drc_details.push({
          group: grp.name, type: e.errorType, net: e.net });
      }
    }
  }
  res.drc_count = count;
  // getRatlines is paginated (default 200); read every page so no ratline is
  // hidden on a larger board (same loop as pcbgen/emit.py).
  const allRats = [];
  let ratCursor = null, moreRats = true;
  for (let i = 0; i < 50 && moreRats; i++) {
    const page = await eda.pcb_Document.getRatlines(
      ratCursor ? { limit: 200, cursor: ratCursor } : { limit: 200 });
    allRats.push(...((page && page.items) || []));
    moreRats = !!(page && page.hasMore && page.nextCursor);
    ratCursor = (page && page.nextCursor) || null;
  }
  res.rats = allRats.map(r => r.net);
  res.pads = {};
  // Component identity (LCSC + footprint/name) is compared against the board
  // model so a cost swap persisted to board.yaml but not to the PCB cannot
  // pass silently.
  res.parts = {};
  const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
  for (const id of (ids || [])) {
    const c = await eda.pcb_PrimitiveComponent.get(id);
    const ref = c.getState_Designator();
    let supplierId = null, footprint = null, name = null;
    try { supplierId = c.getState_SupplierId ? c.getState_SupplierId() : null; }
    catch (e) {}
    try { footprint = c.getState_Footprint ? c.getState_Footprint() : null; }
    catch (e) {}
    try { name = c.getState_Name ? c.getState_Name() : null; }
    catch (e) {}
    res.parts[ref] = { supplierId, footprint, name };
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    res.pads[ref] = {};
    for (const p of (pins || [])) {
      res.pads[ref][String(p.getState_PadNumber())] = p.getState_Net();
    }
  }
  try {
    const dfm = await eda.pcb_Dfm.checkDfm({});
    // Only trust a well-formed verdict. A null/{} result or one without an
    // `issues` array must stay unverified rather than silently pass.
    if (dfm && Array.isArray(dfm.issues)) {
      res.dfm_ok = dfm.issues.length === 0;
    } else {
      res.dfm_error = 'DFM 返回结果不可识别';
    }
  } catch (e) { res.dfm_error = String(e).slice(0, 160); }
} catch (e) { res.errors.push('drc: ' + String(e).slice(0, 160)); }
return res;
"""


def _expected_pads(board_doc: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for net, members in (board_doc.get("nets") or {}).items():
        for m in members:
            ref, sep, pin = str(m).partition(".")
            if not sep or not pin:
                continue
            out.setdefault(ref, {})[pin] = net
    return out


def _errors(raw: dict, prefix: str) -> list[dict]:
    return [{"error": e} for e in (raw.get("errors") or [])
            if str(e).startswith(prefix)]


def _supplier_id(value) -> str | None:
    """Normalise the editor's supplier id field to a plain LCSC string.

    The editor may return a string or an object depending on the build; read
    the common key names and fail closed (``None``) on anything unrecognised.
    """
    if isinstance(value, dict):
        for key in ("supplierId", "supplier_id", "id", "lcsc", "value", "name"):
            if value.get(key):
                return str(value[key]).strip()
        return None
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _compare_netlist(board_doc: dict, actual, parts=None
                     ) -> tuple[str, list[dict]]:
    """Bidirectional board-vs-PCB comparison.

    Fails on any expected/actual net mismatch, on PCB copper tied to a net that
    the board model does not declare (spurious/NC shorts), and on a PCB part
    that has no board-model instance. Every board instance carrying an LCSC
    must also exist on the PCB with the same ``supplierId``: a cost swap
    persisted to board.yaml but not to the PCB must not pass. A missing PCB
    pad map is unverified.
    """
    if actual is None:
        return "unverified", [{"reason": "PCB 焊盘数据不可用"}]
    expected = _expected_pads(board_doc)
    instances = board_doc.get("instances") or {}
    identity = parts if isinstance(parts, dict) else {}
    mismatches: list[dict] = []
    for ref in sorted(set(expected) | set(actual)):
        if ref not in instances:
            mismatches.append({"ref": ref,
                               "reason": "PCB 器件不在板模型中"})
            continue
        exp_pins = expected.get(ref) or {}
        act_pins = actual.get(ref) or {}
        for pin, net in exp_pins.items():
            got = act_pins.get(pin)
            if got != net:
                mismatches.append({"ref": ref, "pin": pin,
                                   "expected": net, "actual": got})
        for pin, net in act_pins.items():
            if pin in exp_pins:
                continue
            if net:  # unconnected/NC pads are allowed
                mismatches.append({"ref": ref, "pin": pin, "actual": net,
                                   "reason": "PCB 焊盘网络不在板模型中"})
    # Component identity: board lcsc must be what the PCB carries. This is the
    # independent guard against a cost-repair swap that only reached board.yaml.
    for ref, inst in instances.items():
        if not isinstance(inst, dict):
            continue
        lcsc = inst.get("lcsc")
        if not lcsc:
            continue
        part = identity.get(ref)
        if not isinstance(part, dict):
            mismatches.append({"ref": ref, "lcsc": lcsc,
                               "reason": "PCB 上缺少该器件"})
            continue
        got = _supplier_id(part.get("supplierId"))
        if got != str(lcsc).strip():
            mismatches.append({"ref": ref, "expected_lcsc": lcsc,
                               "actual_lcsc": got,
                               "reason": "PCB 器件料号与板模型不一致"})
    return ("fail" if mismatches else "pass"), mismatches[:20]


_NETLIST_ERROR_GROUP = "netlist error"
_NETLIST_ERROR_NOTE = ("importChanges 在 headless 下为空操作；"
                      "网表已由 pad-net 比对独立核验")


def _is_netlist_error(group) -> bool:
    return (isinstance(group, str)
            and _NETLIST_ERROR_GROUP in group.strip().lower())


def _drc_error_counts(raw: dict) -> tuple[int, int]:
    """Return ``(netlist_errors, other_errors)`` from the DRC payload.

    Prefer the per-group summary (uncapped) and fall back to the detail list
    for older/fake payloads. ``drc_count`` covers details truncated at 40, so
    never let a hidden clearance error slip through as a netlist-only pass.
    """
    details = raw.get("drc_details") or []
    groups = raw.get("drc_groups")
    if isinstance(groups, dict) and groups:
        netlist = other = 0
        for name, n in groups.items():
            if isinstance(n, bool) or not isinstance(n, (int, float)):
                # A malformed count must not read as zero: count it as a real
                # (non-netlist) error so the DRC cannot pass silently.
                other += 1
                continue
            if _is_netlist_error(name):
                netlist += int(n)
            else:
                other += int(n)
        return netlist, other
    netlist = sum(1 for d in details
                  if isinstance(d, dict) and _is_netlist_error(d.get("group")))
    detail_other = sum(1 for d in details
                       if not (isinstance(d, dict)
                               and _is_netlist_error(d.get("group"))))
    total = raw.get("drc_count")
    if isinstance(total, bool) or not isinstance(total, (int, float)):
        total = len(details)
    return netlist, max(detail_other, int(total) - netlist)


def run_eda_checks(adapter, eda, board_doc: dict) -> list[EdaCheckResult]:
    raw = adapter.invoke(eda.session, CHECK_JS, timeout_ms=300_000)
    checks: list[EdaCheckResult] = []
    erc_errors = raw.get("erc_errors")
    if isinstance(erc_errors, bool) or not isinstance(erc_errors, (int, float)):
        erc_ok = bool(raw.get("erc_ok"))
    else:
        # Verbose ERC is available: fatal/error count decides, warnings do not.
        erc_ok = int(erc_errors) == 0
    checks.append(EdaCheckResult(
        "eda_erc", erc_ok,
        [{"rules": raw.get("erc_rules") or [],
          "count": raw.get("erc_count", 0),
          "errors": erc_errors,
          "warnings": raw.get("erc_warnings", 0)}] + _errors(raw, "erc:")))
    details = raw.get("drc_details") or []
    drc_errors = _errors(raw, "drc:")
    netlist_errors, other_errors = _drc_error_counts(raw)
    known = {"known_headless_netlist_error": netlist_errors,
             "note": _NETLIST_ERROR_NOTE}
    if drc_errors or other_errors:
        # Any geometry/clearance error is a real failure; do not let a
        # netlist-only exception hide it.
        checks.append(EdaCheckResult("eda_drc", False, details + drc_errors))
    elif netlist_errors:
        # Geometry/clearance are clean; the only DRC group is the known
        # headless netlist-comparison limitation.
        checks.append(EdaCheckResult(
            "eda_drc", True,
            [known] + [d for d in details
                       if isinstance(d, dict)
                       and _is_netlist_error(d.get("group"))]))
    else:
        checks.append(EdaCheckResult("eda_drc", bool(raw.get("drc_ok")),
                                     details + drc_errors))
    if netlist_errors:
        # Never a pass: surface the known limitation as unverified. The
        # pad-net comparison (eda_netlist_compare) is the independent check.
        checks.append(EdaCheckResult(
            "eda_netlist_error", None,
            [known] + [d for d in details
                       if isinstance(d, dict)
                       and _is_netlist_error(d.get("group"))]))
    if raw.get("dfm_ok") is None:
        checks.append(EdaCheckResult(
            "eda_dfm", None,
            [{"reason": raw.get("dfm_error") or "DFM 不可用"}]
            + _errors(raw, "drc:")))
    else:
        checks.append(EdaCheckResult("eda_dfm", bool(raw["dfm_ok"])))

    netlist_status, netlist_details = _compare_netlist(
        board_doc, raw.get("pads"), raw.get("parts"))
    checks.append(EdaCheckResult(
        "eda_netlist_compare",
        None if netlist_status == "unverified" else netlist_status == "pass",
        netlist_details + (_errors(raw, "drc:") if netlist_status == "unverified"
                           else [])))

    rats = raw.get("rats")
    if rats is None:
        checks.append(EdaCheckResult(
            "eda_ratlines", None,
            [{"reason": "飞线数据不可用"}] + _errors(raw, "drc:")))
    else:
        checks.append(EdaCheckResult("eda_ratlines", not rats,
                                     [{"rats": rats}] if rats else []))
    return checks
