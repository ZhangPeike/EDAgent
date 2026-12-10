// 1) 补 Q1 几何
const q1 = await eda.lib_Symbol.getGeometry('f7fec7f6401648d4aef23a3ec70d5213', '0819f05c4eef4c71ace90d822a990e87');
// 2) 旋转语义标定：放一个 R0805 rotation=90 在 (0,0)，读回引脚，再删掉
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const sch = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const page = sch.page[0];
const identity = { projectId, schematicName: sch.name, pageName: page.name };
const add = await eda.sch_SourcePrimitiveComponent.add({
  ...identity, libraryUuid: '0819f05c4eef4c71ace90d822a990e87', name: 'AC0805JR-0768RL',
  x: 0, y: 0, designator: 'RCAL', rotation: 90
});
if (!add.ok) throw new Error('calib add fail: ' + add.error.code + ' ' + add.error.message);
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
const geo = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: add.value.primitiveId });
const del = await eda.sch_SourcePrimitiveComponent.remove({ ...identity, primitiveId: add.value.primitiveId });
return { q1, calib: geo.ok ? geo.value.map(p=>({n:p.pinNumber,x:p.x,y:p.y,side:p.side,rot:p.rotation})) : geo.error, del };
