const rats = await eda.pcb_Document.getRatlines();
return { ratCount: (rats||[]).length };
