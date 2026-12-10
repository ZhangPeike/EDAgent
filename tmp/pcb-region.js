const z = await eda.dmt_EditorControl.zoomToAllPrimitives().catch(e=>({err:String(e).slice(0,80)}));
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w7', 2000, r));
const prims = await eda.pcb_Document.getPrimitivesInRegion(-20000, 20000, 20000, -20000, false);
const types = {};
for (const p of (prims||[])) { const t = p.type || (p.getState && p.getState_PrimitiveType && 'st') || 'obj'; types[t] = (types[t]||0)+1; }
return { zoom: z, total: (prims||[]).length, types, sample: (prims||[]).slice(0,4).map(p=>JSON.stringify(p).slice(0,150)) };
