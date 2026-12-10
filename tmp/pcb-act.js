const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs.find(p => p.name === 'PCB2');
// 重新打开并显式激活
await eda.dmt_EditorControl.closeDocument(pcb.uuid).catch(()=>{});
const tabId = await eda.dmt_EditorControl.openDocument(pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId, 60000);
const act = await eda.dmt_EditorControl.activateDocument(pcb.uuid);
const imp = await eda.pcb_Document.importChanges({ force: true });
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w5', 5000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
return { tabId, act, imported: imp, count: (ids||[]).length };
