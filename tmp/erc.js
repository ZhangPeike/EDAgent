const sch = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
const pageUuid = sch.page[0].uuid;
const tabId = await eda.dmt_EditorControl.openDocument(pageUuid);
if (!tabId) throw new Error('openDocument failed');
const ready = await eda.dmt_EditorControl.waitForDocumentReady(tabId, 60000);
const cons = await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(e=>({ok:false,err:String(e).slice(0,100)}));
const violations = await eda.sch_Drc.check(true, false, true);
return { tabId, ready, cons, count: Array.isArray(violations) ? violations.length : null,
  violations: Array.isArray(violations) ? violations.slice(0, 40).map(v => typeof v === 'string' ? v : { type: v.type, code: v.code, msg: (v.message||v.msg||'').slice(0,120) }) : violations };
