const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch1 = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const identity = { projectId, schematicName: sch1.name, pageName: 'P1' };
const res = { added: [], errors: [] };
const geo = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: '93a77948dcac6f76' });
if (!geo.ok) { res.errors.push('geo D1: ' + geo.error.code); return res; }
for (const [pn, net] of [['2', 'LED_K'], ['1', 'D1A']]) {
  const p = geo.value.find(x => String(x.pinNumber) === pn);
  if (!p) { res.errors.push('pin ' + pn); continue; }
  const dx = p.side === 'left' ? -1 : 1;
  const ex = p.x + dx * 20, ey = p.y;
  const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[p.x, p.y], [ex, ey]], net });
  if (!w.ok) { res.errors.push('wire ' + net + ': ' + w.error.code); continue; }
  res.added.push(net + '@' + ex + ',' + ey);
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
