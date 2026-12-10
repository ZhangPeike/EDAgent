const violations = await eda.sch_Drc.check(true, false, true);
const ft = (violations||[]).filter(v => v.rule === 'FLAGTONET');
const out = { ftPrims: [] };
for (const v of ft) for (const p of (v.primitives||[])) {
  out.ftPrims.push({ id: p.primitiveId, name: p.name });
  const g = await eda.sch_SourcePrimitiveComponent.get({ projectId: (await eda.dmt_Project.getCurrentProjectInfo()).uuid, schematicName: (await eda.dmt_Schematic.getAllSchematicsInfo())[0].name, pageName: 'P1', primitiveId: p.primitiveId }).catch(e=>({ok:false,error:e.message}));
  out.ftPrims[out.ftPrims.length-1].info = g.ok ? g.value : g.error;
}
return out;
