const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs.find(p => p.name === 'PCB2');
const tabId = await eda.dmt_EditorControl.openDocument(pcb.uuid);
const ready = tabId ? await eda.dmt_EditorControl.waitForDocumentReady(tabId, 60000) : false;
const imp = await eda.pcb_Document.importChanges({ force: true });
const comps = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
return { pcbUuid: pcb.uuid, tabId, ready, imported: imp, compCount: (comps||[]).length };
