await new Promise(r => eda.sys_Timer.setTimeoutTimer('w1', 2000, r));
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const all = await eda.pcb_PrimitiveComponent.getAll();
return { count: (ids||[]).length, comps: (all||[]).slice(0,30).map(c => ({ des: c.designator || (c.properties||{})['Designator'], x: c.x, y: c.y, rot: c.rotation, layer: c.layer, primId: c.primitiveId || c.primitiveId || c.id })) };
