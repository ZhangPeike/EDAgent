const s = await eda.pcb_Drc.check({ });
return JSON.stringify(s).slice(0, 1500);
