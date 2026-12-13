"""JS payload for the schematic Source API (stubs + net labels/flags)."""
from __future__ import annotations

import json

TEMPLATE = r"""
const JOB = __JOB__;
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
if (!schs || !schs.length) throw new Error('工程内没有原理图');
const sch = schs[0];
const page = (sch.page && sch.page[0]) || {};
const identity = { projectId, schematicName: sch.name, pageName: page.name };
const res = { placed: [], placed_ok: 0, stubs: 0, labels: 0, flags: 0, nc: 0,
              errors: [], map: [], erc: false, erc_rules: [] };
const primIds = {};
for (const p of JOB.parts) {
  const r = await eda.sch_SourcePrimitiveComponent.add({
    ...identity, libraryUuid: p.libraryUuid, name: p.symbolName,
    x: p.x, y: p.y, designator: p.designator, rotation: p.rotation
  });
  res.placed.push({ ref: p.ref, ok: r.ok, code: r.ok ? undefined : r.error.code });
  if (r.ok) { primIds[p.ref] = r.value.primitiveId; res.placed_ok++; }
  else res.errors.push('add ' + p.ref + ': ' + r.error.code);
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});
const pinByDes = {};
for (const p of JOB.parts) {
  if (!primIds[p.ref]) continue;
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: primIds[p.ref] });
  if (g.ok) pinByDes[p.ref] = g.value;
  else res.errors.push('pinGeo ' + p.ref + ': ' + g.error.code);
}
const GRID = 10;
const snapNear = v => Math.round(v / GRID) * GRID;
const snapOut = (v, d) => d > 0 ? Math.ceil(v / GRID) * GRID
                               : Math.floor(v / GRID) * GRID;
const sideSeq = {};
const done = new Set();
const coordNet = {};
const usedPins = new Set();
const dirOf = { left: [-1, 0], right: [1, 0], top: [0, 1], bottom: [0, -1] };
for (const net of Object.keys(JOB.nets)) {
  for (const member of JOB.nets[net]) {
    if (done.has(member)) continue;
    done.add(member);
    usedPins.add(member);
    const dot = member.indexOf('.');
    const ref = member.slice(0, dot), pin = member.slice(dot + 1);
    const list = pinByDes[ref] || [];
    const g = list.find(x => String(x.pinNumber) === String(pin));
    if (!g) { res.errors.push('noPin ' + member); continue; }
    // Two different nets that resolve to the same anchor must not be merged
    // into one label; report the overlap instead of silently dropping one.
    const coord = Math.round(g.x) + ',' + Math.round(g.y);
    if (coordNet[coord] !== undefined) {
      if (coordNet[coord] !== net) {
        res.errors.push('net overlap ' + coord + ' ' + coordNet[coord] + '/' + net);
      }
      continue;
    }
    coordNet[coord] = net;
    const [dx, dy] = dirOf[g.side] || [1, 0];
    const sk = ref + ':' + g.side;
    let len = 20;
    if (['left', 'right', 'top', 'bottom'].includes(g.side)) {
      sideSeq[sk] = (sideSeq[sk] || 0) + 1;
      len = 20 + 10 * ((sideSeq[sk] - 1) % 4);
    }
    // Net labels/flags must sit on the 10-unit grid. Pins can be 5 units off
    // it, so jog the stub's final segment onto the grid.
    let ex, ey, line;
    if (dx !== 0) {
      ex = snapOut(g.x + dx * len, dx);
      ey = snapNear(g.y);
      line = ey === g.y ? [[g.x, g.y], [ex, ey]]
                        : [[g.x, g.y], [ex, g.y], [ex, ey]];
    } else {
      ey = snapOut(g.y + dy * len, dy);
      ex = snapNear(g.x);
      line = ex === g.x ? [[g.x, g.y], [ex, ey]]
                        : [[g.x, g.y], [g.x, ey], [ex, ey]];
    }
    const w = await eda.sch_SourcePrimitiveWire.add({ ...identity,
      line, net });
    if (!w.ok) { res.errors.push('wire ' + member + ': ' + w.error.code); continue; }
    res.stubs++;
    const entry = { ref, pin, net, componentId: primIds[ref],
                    wireId: (w.value || {}).primitiveId };
    let termOk = false;
    if (net === 'GND' && dy === -1) {
      const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({
        ...identity, type: 'Ground', net, x: ex, y: ey });
      if (f.ok) {
        res.flags++; entry.flagId = (f.value || {}).primitiveId; termOk = true;
      } else res.errors.push('flag ' + member + ': ' + f.error.code);
    } else if (net === '+5V' && dy === 1) {
      const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({
        ...identity, type: 'Power', net, x: ex, y: ey });
      if (f.ok) {
        res.flags++; entry.flagId = (f.value || {}).primitiveId; termOk = true;
      } else res.errors.push('flag ' + member + ': ' + f.error.code);
    } else {
      const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({
        ...identity, net, x: ex, y: ey });
      if (l.ok) {
        res.labels++; entry.labelId = (l.value || {}).primitiveId; termOk = true;
      } else res.errors.push('label ' + member + ': ' + l.error.code);
    }
    // Only record a map entry when its terminating label/flag exists.
    if (termOk) res.map.push(entry);
  }
}
// Only the caller-provided NC set is applied. Pins that are neither netted
// nor listed as NC stay unconnected and are reported as errors so the writer
// fails closed instead of masking missing netlist members with derived NCs.
const ncSet = new Set(JOB.nc || []);
for (const p of JOB.parts) {
  for (const g of (pinByDes[p.ref] || [])) {
    const member = p.ref + '.' + g.pinNumber;
    if (!usedPins.has(member) && !ncSet.has(member)) {
      res.errors.push('unconnected ' + member);
    }
  }
}
for (const member of ncSet) {
  const dot = member.indexOf('.');
  const ref = member.slice(0, dot), pin = member.slice(dot + 1);
  const list = pinByDes[ref] || [];
  const g = list.find(x => String(x.pinNumber) === String(pin));
  if (!g || !g.pinId || !primIds[ref]) { res.errors.push('noPin ' + member); continue; }
  const n = await eda.sch_SourcePin.setNoConnect({
    ...identity, primitiveId: primIds[ref], pinId: g.pinId, noConnect: true });
  if (n.ok) res.nc++;
  else res.errors.push('nc ' + member + ': ' + n.error.code);
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});
const tabId = await eda.dmt_EditorControl.openDocument(page.uuid).catch(() => undefined);
if (tabId) await eda.dmt_EditorControl.waitForDocumentReady(tabId, 60000).catch(() => false);
const consistent = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 })
  .catch(() => null);
res.consistent = consistent ? !!consistent.ok : null;
const ercDetails = await eda.sch_Drc.check(true, false, true);
res.erc_rules = Array.isArray(ercDetails)
  ? [...new Set(ercDetails.map(v => v && v.rule).filter(Boolean))] : [];
res.erc_detail = Array.isArray(ercDetails) ? ercDetails.length : 0;
// Strict boolean mode counts warnings as failures (editor docs). Gate only on
// fatal/error entries; a warning is recorded but must not block the build.
// Unknown/string codes fail closed.
const ercFatal = v => !v || typeof v === 'string' || v.type !== 'warn';
if (Array.isArray(ercDetails)) {
  res.erc_errors = ercDetails.filter(ercFatal).length;
  res.erc_warnings = ercDetails.filter(
    v => v && typeof v === 'object' && v.type === 'warn').length;
  res.erc = res.erc_errors === 0;
} else {
  res.erc = false;
}
return res;
"""


def emit_js(job: dict) -> str:
    return TEMPLATE.replace("__JOB__", json.dumps(job, ensure_ascii=False))
