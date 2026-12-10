const del = await eda.dmt_Board.deleteBoard('Board2');
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
return { del, schs: schs.map(s=>({name:s.name,uuid:s.uuid,board:s.parentBoardName})), pcbs: pcbs.map(p=>({name:p.name,uuid:p.uuid,board:p.parentBoardName})) };
