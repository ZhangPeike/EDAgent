const boards = await eda.dmt_Board.getAllBoardsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const tabId = '35849ef65b2d7a31@502ab1454619988a69a49406c221a53e0041105b714cc8faa6d5b20747b4e8a1';
let act = null;
try { act = await eda.dmt_EditorControl.activateDocument(tabId); } catch(e) { act = 'err:' + e.message; }
const imp = await eda.pcb_Document.importChanges({ force: true });
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w6', 5000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
return { boards: boards.map(b=>({name:b.name, sch:b.schematic&&b.schematic.uuid, pcb:b.pcb&&b.pcb.uuid})),
  pcbs: pcbs.map(p=>({name:p.name,uuid:p.uuid,board:p.parentBoardName})),
  schs: schs.map(s=>({name:s.name,uuid:s.uuid,board:s.parentBoardName})),
  act, imported: imp, count: (ids||[]).length };
