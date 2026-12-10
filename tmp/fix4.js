const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch1 = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const page1 = sch1.page[0];
const identity = { projectId, schematicName: sch1.name, pageName: page1.name };
const LIB = '0819f05c4eef4c71ace90d822a990e87';
const res = { errors: [], steps: [] };
// 1) 删 D1/C5 的旧线（正确的 WIRE 组 id）
for (const wid of ['e0486a0c7a2a59d7', 'ee4cc82a942e536e', 'ae20bf9cf6fb001c', '9025b5ed5c8a63ef']) {
  const r = await eda.sch_SourcePrimitiveWire.remove({ ...identity, primitiveId: wid });
  r.ok ? res.steps.push({ rmWire: wid }) : res.errors.push('rmWire ' + wid + ': ' + r.error.code);
}
// 2) 删 C5 旗标
const rf = await eda.sch_SourcePrimitiveComponent.remove({ ...identity, primitiveId: '0cb4ce0cbbc49045' });
rf.ok ? res.steps.push({ rmFlag: true }) : res.errors.push('rmFlag: ' + rf.error.code);
// 3) 删除 C5/D1 组件
const rc5 = await eda.sch_SourcePrimitiveComponent.remove({ ...identity, primitiveId: 'd4d7503c818baf39' });
const rd1 = await eda.sch_SourcePrimitiveComponent.remove({ ...identity, primitiveId: '1cb8f87062f9a39c' });
res.steps.push({ rc5: rc5.ok, rd1: rd1.ok });
if (!rc5.ok) res.errors.push('rmC5: ' + rc5.error.code);
if (!rd1.ok) res.errors.push('rmD1: ' + rd1.error.code);
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
// 4) 重放 C5/D1（走 add 干净路径）
const a5 = await eda.sch_SourcePrimitiveComponent.add({ ...identity, libraryUuid: LIB, name: 'GCG21BR91H104KA03L', x: 740, y: 250, designator: 'C5' });
const a1 = await eda.sch_SourcePrimitiveComponent.add({ ...identity, libraryUuid: LIB, name: 'KT-0805R', x: 880, y: 599, designator: 'D1' });
res.steps.push({ a5: a5.ok, a1: a1.ok });
if (!a5.ok) res.errors.push('addC5: ' + a5.error.code);
if (!a1.ok) res.errors.push('addD1: ' + a1.error.code);
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
// 5) 重连引线
const dirOf = { left: [-1,0], right: [1,0], top: [0,1], bottom: [0,-1] };
async function stub(primId, pinNumber, net, mode) {
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: primId });
  if (!g.ok) { res.errors.push('geo: ' + g.error.code); return; }
  const p = g.value.find(x => String(x.pinNumber) === String(pinNumber));
  if (!p) { res.errors.push('pin ' + pinNumber); return; }
  const [dx, dy] = dirOf[p.side] || [1,0];
  const ex = p.x + dx * 20, ey = p.y + dy * 20;
  const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[p.x, p.y], [ex, ey]], net });
  if (!w.ok) { res.errors.push('wire ' + net + ': ' + w.error.code); return; }
  if (mode === 'ground') {
    const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({ ...identity, type: 'Ground', net, x: ex, y: ey });
    if (!f.ok) res.errors.push('flag: ' + f.error.code);
  } else {
    const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...identity, net, x: ex, y: ey });
    if (!l.ok) res.errors.push('label ' + net + ': ' + l.error.code);
  }
}
if (a5.ok) { await stub(a5.value.primitiveId, '1', 'GND', 'ground'); await stub(a5.value.primitiveId, '2', 'CONT', 'label'); }
if (a1.ok) { await stub(a1.value.primitiveId, '2', 'LED_K', 'label'); await stub(a1.value.primitiveId, '1', 'D1A', 'label'); }
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(()=>{});
const violations = await eda.sch_Drc.check(true, false, true);
res.ercCount = (violations || []).length;
res.ercRules = {};
for (const v of (violations || [])) res.ercRules[v.rule] = (res.ercRules[v.rule] || 0) + 1;
return res;
