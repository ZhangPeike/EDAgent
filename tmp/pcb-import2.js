const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs.find(p => p.name === 'PCB2');
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const imp = await eda.pcb_Document.importChanges({ uuid: schs[0].uuid, force: true });
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w2', 3000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const all = await eda.pcb_PrimitiveComponent.getAll();
return { imported: imp, count: (ids||[]).length, sample: (all||[]).slice(0,3) };
