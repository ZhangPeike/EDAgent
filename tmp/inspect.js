const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch1 = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const identity = { projectId, schematicName: sch1.name, pageName: 'P1' };
const out = {};
for (const [k, id] of [['C5','d4d7503c818baf39'],['D1','1cb8f87062f9a39c'],['C4','9d4875eac55f0063']]) {
  const g = await eda.sch_SourcePrimitiveComponent.get({ ...identity, primitiveId: id });
  out[k] = g.ok ? { x: g.value.x, y: g.value.y, des: g.value.designator,
    dev: (g.value.properties||{})['Device'], sym: (g.value.properties||{})['Symbol'], fp: (g.value.properties||{})['Footprint'], name: (g.value.properties||{})['Name'] } : g.error.code;
}
return out;
