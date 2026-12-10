const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const boards = await eda.dmt_Board.getAllBoardsInfo ? await eda.dmt_Board.getAllBoardsInfo() : null;
return { schs, pcbs, boards };
