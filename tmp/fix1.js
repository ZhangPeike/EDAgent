const LIB = '0819f05c4eef4c71ace90d822a990e87';
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const page = sch.page[0];
const identity = { projectId, schematicName: sch.name, pageName: page.name };
const res = { errors: [], flags: [], tp: {} };
// 1) TP1/TP2
for (const [des, x, y] of [['TP1', 350, 850], ['TP2', 350, 950]]) {
  const r = await eda.sch_SourcePrimitiveComponent.add({ ...identity, libraryUuid: LIB, name: 'RH-5014', x, y, designator: des });
  if (!r.ok) { res.errors.push('tp add ' + des + ': ' + r.error.code); continue; }
  res.tp[des] = r.value.primitiveId;
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
// 2) TP stubs + labels
const netByDes = { TP1: 'BATT', TP2: 'BAT_N' };
const dirOf = { left: [-1,0], right: [1,0], top: [0,1], bottom: [0,-1] };
for (const des of Object.keys(res.tp)) {
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: res.tp[des] });
  if (!g.ok) { res.errors.push('tp geo ' + des + ': ' + g.error.code); continue; }
  const p = g.value[0];
  res.tp[des + '_pin'] = { x: p.x, y: p.y, side: p.side, n: p.pinNumber };
  const [dx, dy] = dirOf[p.side] || [1, 0];
  const ex = p.x + dx * 20, ey = p.y + dy * 20;
  const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[p.x, p.y], [ex, ey]], net: netByDes[des] });
  if (!w.ok) { res.errors.push('tp wire ' + des + ': ' + w.error.code); continue; }
  const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...identity, net: netByDes[des], x: ex, y: ey });
  if (!l.ok) res.errors.push('tp label ' + des + ': ' + l.error.code);
}
// 3) flags at known stub ends (rot0 placements)
const F = [
  ['Ground', 'GND', 500, 210], ['Power', '+5V', 500, 290],
  ['Ground', 'GND', 1150, 210], ['Ground', 'GND', 600, 910],
  ['Ground', 'GND', 2050, 160], ['Ground', 'GND', 2050, 260],
  ['Ground', 'GND', 1750, 110], ['Ground', 'GND', 900, 400]
];
for (const [type, net, x, y] of F) {
  const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({ ...identity, type, net, x, y });
  res.flags.push({ type, x, y, ok: f.ok, code: f.ok ? undefined : f.error.code });
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(()=>{});
return res;
