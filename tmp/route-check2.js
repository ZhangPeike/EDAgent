const rats = await eda.pcb_Document.getRatlines();
return { rats: (rats||[]).length, sample: (rats||[]).slice(0,3).map(r=>JSON.stringify(r).slice(0,120)) };
