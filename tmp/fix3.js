const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch1 = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const page1 = sch1.page[0];
const identity = { projectId, schematicName: sch1.name, pageName: page1.name };
const res = { steps: [], errors: [] };
// 1) 试探 alpha 图页栅格更新（失败不影响主流程）
try {
  const ds = eda.dmt_SourceSchematic;
  if (ds && typeof ds.updatePage === 'function') {
    const r = await ds.updatePage({ projectId, schematicName: sch1.name, pageName: page1.name, grid: { x: 2, y: 2 } });
    res.steps.push({ grid: r && r.ok !== undefined ? r.ok : 'called' });
  } else res.steps.push({ grid: 'api-absent' });
} catch (e) { res.steps.push({ grid: 'err:' + String(e).slice(0, 60) }); }
// 2) 删除 5 条受影响导线
for (const wid of ['8920187363851fb8', 'fd1db795a922f157', '87a3a2d6f2f4615e', '68b0278457357446', 'd547d639609df1ed']) {
  const r = await eda.sch_SourcePrimitiveWire.remove({ ...identity, primitiveId: wid });
  r.ok ? res.steps.push({ rmWire: wid }) : res.errors.push('rmWire ' + wid + ': ' + r.error.code);
}
// 3) 删除 C5 旧 GND 符号
const rf = await eda.sch_SourcePrimitiveComponent.remove({ ...identity, primitiveId: '7a8fd4bd5ebb6e98' });
rf.ok ? res.steps.push({ rmFlag: true }) : res.errors.push('rmFlag: ' + rf.error.code);
// 4) 移动 C5 → (740,250)，D1 → (880,599)
const mc5 = await eda.sch_SourcePrimitiveComponent.update({ ...identity, primitiveId: 'd4d7503c818baf39', x: 740, y: 250 });
const md1 = await eda.sch_SourcePrimitiveComponent.update({ ...identity, primitiveId: '1cb8f87062f9a39c', x: 880, y: 599 });
res.steps.push({ mc5: mc5.ok, md1: md1.ok });
if (!mc5.ok) res.errors.push('mvC5: ' + mc5.error.code);
if (!md1.ok) res.errors.push('mvD1: ' + md1.error.code);
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
// 5) 重建引线（新几何）
const dirOf = { left: [-1,0], right: [1,0], top: [0,1], bottom: [0,-1] };
async function stub(des, pinNumber, net, mode) {
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: des });
  if (!g.ok) { res.errors.push('geo ' + des + ': ' + g.error.code); return; }
  const p = g.value.find(x => String(x.pinNumber) === String(pinNumber));
  if (!p) { res.errors.push('pin ' + des + '.' + pinNumber); return; }
  const [dx, dy] = dirOf[p.side] || [1,0];
  const ex = p.x + dx * 20, ey = p.y + dy * 20;
  const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[p.x, p.y], [ex, ey]], net });
  if (!w.ok) { res.errors.push('wire ' + des + '.' + pinNumber + ': ' + w.error.code); return; }
  if (mode === 'ground') {
    const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({ ...identity, type: 'Ground', net, x: ex, y: ey });
    if (!f.ok) res.errors.push('flag ' + des + ': ' + f.error.code);
  } else {
    const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...identity, net, x: ex, y: ey });
    if (!l.ok) res.errors.push('label ' + des + '.' + pinNumber + ': ' + l.error.code);
  }
}
// C4.1 GND（旗标已在 (790,280)，补线即合并）→ 直接加线，不带 label/flag
{
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: '9d4875eac55f0063' });
  const p = g.ok ? g.value.find(x => String(x.pinNumber) === '1') : null;
  if (p) {
    const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[p.x, p.y], [p.x, p.y - 20]], net: 'GND' });
    w.ok ? res.steps.push({ c41: true }) : res.errors.push('c41: ' + w.error.code);
  } else res.errors.push('c41 pin');
}
await stub('d4d7503c818baf39', '1', 'GND', 'ground');   // C5 pin1
await stub('d4d7503c818baf39', '2', 'CONT', 'label');  // C5 pin2
await stub('1cb8f87062f9a39c', '2', 'LED_K', 'label'); // D1 K
await stub('1cb8f87062f9a39c', '1', 'D1A', 'label');   // D1 A
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(()=>{});
const violations = await eda.sch_Drc.check(true, false, true);
res.ercCount = (violations || []).length;
res.ercRules = {};
for (const v of (violations || [])) res.ercRules[v.rule] = (res.ercRules[v.rule] || 0) + 1;
return res;
