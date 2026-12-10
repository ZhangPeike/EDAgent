const rats = await eda.pcb_Document.getRatlines();
return { type: typeof rats, json: JSON.stringify(rats).slice(0, 800) };
