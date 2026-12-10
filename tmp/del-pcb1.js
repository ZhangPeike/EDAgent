const del = await eda.dmt_Pcb.deletePcb('a5467b001e57d3e7');
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
return { del, pcbs: pcbs.map(p=>({name:p.name,board:p.parentBoardName})) };
