const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs.find(p => p.name === 'PCB2');
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const imp1 = await eda.pcb_Document.importChanges({ uuid: schs[0].uuid, force: true });
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w3', 3000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
// 区域查询兜底
const region = await eda.pcb_Document.getPrimitivesInRegion({ x1: -10000, y1: -10000, x2: 10000, y2: 10000 }).catch(e=>({error:e.message}));
return { imp1, ids, regionCount: region && region.length !== undefined ? region.length : JSON.stringify(region).slice(0,200) };
