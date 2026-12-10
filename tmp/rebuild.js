await eda.dmt_Board.deleteBoard('Board1');
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const boardName = await eda.dmt_Board.createBoard();
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
return { boardName, schs: schs.map(s=>({name:s.name,uuid:s.uuid,board:s.parentBoardName,page:(s.page||[]).map(p=>p.name)})), pcbs: pcbs.map(p=>({name:p.name,board:p.parentBoardName})) };
