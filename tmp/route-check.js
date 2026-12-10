const rats = await eda.pcb_Document.getRatlines();
const prims = await eda.pcb_Document.getPrimitivesInRegion(-20000, 20000, 20000, -20000, false);
const types = {};
for (const p of (prims||[])) { let t = '?'; try { t = p.getState_PrimitiveType ? String(p.getState_PrimitiveType()) : '?'; } catch(e) {} types[t] = (types[t]||0)+1; }
let layerStats = {};
for (const p of (prims||[])) { try { const t = p.getState_PrimitiveType(); const l = p.getState_Layer ? p.getState_Layer() : '?'; if (t === '2') layerStats[l] = (layerStats[l]||0)+1; } catch(e) {} }
return { rats: (rats||[]).length, total: (prims||[]).length, types, layerStats };
