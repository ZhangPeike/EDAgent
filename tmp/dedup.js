const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch1 = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const identity = { projectId, schematicName: sch1.name, pageName: 'P1' };
const res = { removed: [], added: [], errors: [] };
for (const wid of ['382ef5c1135a5e0f', '43c78014029610f9', '4020256c59453233', '71e3d044ee43d2b6']) {
  const r = await eda.sch_SourcePrimitiveWire.remove({ ...identity, primitiveId: wid });
  r.ok ? res.removed.push(wid) : res.errors.push('rm ' + wid + ': ' + r.error.code);
}
const dirOf = { left: [-1,0], right: [1,0] };
const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: (await (async()=>{const recs=(await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: '1cb8f87062f9a39c' }));return {value:{primitiveId:'1cb8f87062f9a39c'}}})()) });
// 直接用 D1 当前引脚坐标重连
const geo = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: '1cb8f87062f9a39c' });
if (!geo.ok) { res.errors.push('geo D1: ' + geo.error.code); return res; }
for (const [pn, net] of [['2', 'LED_K'], ['1', 'D1A']]) {
  const p = geo.value.find(x => String(x.pinNumber) === pn);
  const dx = p.side === 'left' ? -1 : 1;
  const ex = p.x + dx * 20, ey = p.y;
  const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[p.x, p.y], [ex, ey]], net });
  if (!w.ok) { res.errors.push('wire ' + net + ': ' + w.error.code); continue; }
  res.added.push(net);
  const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...identity, net, x: ex, y: ey });
  if (!l.ok) res.errors.push('label ' + net + ': ' + l.error.code);
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(()=>{});
const violations = await eda.sch_Drc.check(true, false, true);
res.ercCount = (violations || []).length;
res.ercRules = {};
for (const v of (violations || [])) res.ercRules[v.rule] = (res.ercRules[v.rule] || 0) + 1;
return res;
