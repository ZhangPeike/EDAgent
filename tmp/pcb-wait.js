const imp = await eda.pcb_Document.importChanges({ force: true });
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w4', 10000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const all = await eda.pcb_PrimitiveComponent.getAll();
return { imported: imp, count: (ids||[]).length, allLen: (all||[]).length };
