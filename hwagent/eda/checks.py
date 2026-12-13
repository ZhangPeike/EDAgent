"""Editor verdicts: ERC, DRC, DFM, netlist comparison, ratlines."""
from __future__ import annotations

import json

from .base import EdaCheckResult

CHECK_JS = r"""
const res = { erc_ok: null, erc_rules: [], erc_count: 0,
              drc_ok: null, drc_count: 0, drc_details: [],
              dfm_ok: null, dfm_error: null, rats: [], pads: {}, errors: [] };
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
  const rats = await eda.pcb_Document.getRatlines();
  res.rats = (rats.items || []).map(r => r.net);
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
    res.dfm_ok = !(dfm && dfm.issues && dfm.issues.length);
  } catch (e) { res.dfm_error = String(e).slice(0, 160); }
} catch (e) { res.errors.push('drc: ' + String(e).slice(0, 160)); }
return res;
"""


def _expected_pads(board_doc: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for net, members in (board_doc.get("nets") or {}).items():
        for m in members:
            ref, pin = m.split(".", 1)
            out.setdefault(ref, {})[pin] = net
    return out


def run_eda_checks(adapter, eda, board_doc: dict) -> list[EdaCheckResult]:
    raw = adapter.invoke(eda.session, CHECK_JS, timeout_ms=300_000)
    checks: list[EdaCheckResult] = []
    checks.append(EdaCheckResult("eda_erc", bool(raw.get("erc_ok")),
                                 [{"rules": raw.get("erc_rules") or [],
                                   "count": raw.get("erc_count", 0)}]))
    checks.append(EdaCheckResult("eda_drc", bool(raw.get("drc_ok")),
                                 raw.get("drc_details") or []))
    if raw.get("dfm_ok") is None:
        checks.append(EdaCheckResult("eda_dfm", None,
                                     [{"reason": raw.get("dfm_error") or "DFM 不可用"}]))
    else:
        checks.append(EdaCheckResult("eda_dfm", bool(raw["dfm_ok"])))
    expected = _expected_pads(board_doc)
    actual = raw.get("pads") or {}
    mismatches = []
    for ref, pins in expected.items():
        for pin, net in pins.items():
            got = (actual.get(ref) or {}).get(pin)
            if got != net:
                mismatches.append({"ref": ref, "pin": pin,
                                   "expected": net, "actual": got})
    checks.append(EdaCheckResult("eda_netlist_compare", not mismatches,
                                 mismatches[:20]))
    checks.append(EdaCheckResult("eda_ratlines", not raw.get("rats"),
                                 [{"rats": raw.get("rats") or []}]))
    return checks
