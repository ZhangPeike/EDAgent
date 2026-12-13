"""Editor verdicts: ERC, DRC, DFM, netlist comparison, ratlines."""
from __future__ import annotations

from .base import EdaCheckResult

CHECK_JS = r"""
const res = { erc_ok: null, erc_rules: [], erc_count: 0,
              drc_ok: null, drc_count: 0, drc_details: [],
              dfm_ok: null, dfm_error: null, rats: null, pads: null,
              errors: [] };
try {
  const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
  const sch = schs[0];
  const tab = await eda.dmt_EditorControl.openDocument(sch.page[0].uuid);
  if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
             await eda.dmt_EditorControl.activateDocument(tab); }
  res.erc_ok = await eda.sch_Drc.check(true, false, false);
  const details = await eda.sch_Drc.check(true, false, true);
  res.erc_count = Array.isArray(details) ? details.length : 0;
  res.erc_rules = Array.isArray(details)
    ? [...new Set(details.map(v => v.rule))] : [];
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
  const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
  for (const id of (ids || [])) {
    const c = await eda.pcb_PrimitiveComponent.get(id);
    const ref = c.getState_Designator();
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


def _compare_netlist(board_doc: dict, actual) -> tuple[str, list[dict]]:
    """Bidirectional board-vs-PCB comparison.

    Fails on any expected/actual net mismatch, on PCB copper tied to a net that
    the board model does not declare (spurious/NC shorts), and on a PCB part
    that has no board-model instance. A missing PCB pad map is unverified.
    """
    if actual is None:
        return "unverified", [{"reason": "PCB 焊盘数据不可用"}]
    expected = _expected_pads(board_doc)
    instances = board_doc.get("instances") or {}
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
    return ("fail" if mismatches else "pass"), mismatches[:20]


def run_eda_checks(adapter, eda, board_doc: dict) -> list[EdaCheckResult]:
    raw = adapter.invoke(eda.session, CHECK_JS, timeout_ms=300_000)
    checks: list[EdaCheckResult] = []
    checks.append(EdaCheckResult(
        "eda_erc", bool(raw.get("erc_ok")),
        [{"rules": raw.get("erc_rules") or [],
          "count": raw.get("erc_count", 0)}] + _errors(raw, "erc:")))
    checks.append(EdaCheckResult(
        "eda_drc", bool(raw.get("drc_ok")),
        (raw.get("drc_details") or []) + _errors(raw, "drc:")))
    if raw.get("dfm_ok") is None:
        checks.append(EdaCheckResult(
            "eda_dfm", None,
            [{"reason": raw.get("dfm_error") or "DFM 不可用"}]
            + _errors(raw, "drc:")))
    else:
        checks.append(EdaCheckResult("eda_dfm", bool(raw["dfm_ok"])))

    netlist_status, netlist_details = _compare_netlist(board_doc,
                                                       raw.get("pads"))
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
