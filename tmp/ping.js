const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
return { ping: true, pcbs: pcbs.map(p=>p.name) };
