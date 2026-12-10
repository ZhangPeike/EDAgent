const rats = await eda.pcb_Document.getRatlines();
const items = rats.items || [];
const byNet = {};
for (const r of items) byNet[r.net] = (byNet[r.net]||0)+1;
return { count: items.length, byNet };
