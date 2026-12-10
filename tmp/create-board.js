const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const boardName = await eda.dmt_Board.createBoard();
if (!boardName) throw new Error('createBoard failed');
await eda.dmt_Project.waitForReady(boardName, 60000).catch(()=>{});
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo ? await eda.dmt_Pcb.getAllPcbsInfo() : null;
return { projectId, boardName, schs, pcbs };
