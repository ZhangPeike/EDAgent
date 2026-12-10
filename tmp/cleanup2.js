const s = await eda.dmt_Schematic.deleteSchematic('b5b9feb49bc1b504');
const p = await eda.dmt_Pcb.deletePcb('e7dd06bebe122ae9');
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
return { s, p, schs: schs.map(x=>x.name), pcbs: pcbs.map(x=>x.name) };
