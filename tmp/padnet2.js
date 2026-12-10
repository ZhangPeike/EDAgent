const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
let u1 = null;
for (const id of ids) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  if (c.getState_Designator() === 'U1') { u1 = id; break; }
}
const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(u1);
const p1 = (pins||[]).find(p => p.getState_PadNumber() === '1');
const padId = p1.getState_PrimitiveId();
const m = await eda.pcb_PrimitivePad.modify(padId, { net: 'GND' });
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w15', 2000, r));
const g = await eda.pcb_PrimitivePad.get(padId);
const nets = await eda.pcb_Net.getAllNetsName();
return { mod: m ? { ok: true, net: m.getState_Net() } : null, refreshedNet: g.getState_Net(), nets };
