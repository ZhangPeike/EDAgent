const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs.find(p => p.name === 'PCB2');
// 先打开并激活原理图页
const schTab = await eda.dmt_EditorControl.openDocument(schs[0].page[0].uuid);
await eda.dmt_EditorControl.waitForDocumentReady(schTab, 60000);
await eda.dmt_EditorControl.activateDocument(schTab);
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w8', 1500, r));
// 再打开并激活 PCB
const pcbTab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(pcbTab, 60000);
await eda.dmt_EditorControl.activateDocument(pcbTab);
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w9', 1500, r));
const tabs = await eda.dmt_EditorControl.getTabsBySplitScreenId ? null : null;
const imp = await eda.pcb_Document.importChanges({ uuid: schs[0].uuid, force: true });
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w10', 5000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const nets = await eda.pcb_Net.getAllNetsName();
return { imported: imp, count: (ids||[]).length, nets: (nets||[]).length };
