const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
let u1 = null;
for (const id of ids) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  if (c.getState_Designator() === 'U1') { u1 = id; break; }
}
const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(u1);
const p1 = (pins||[]).find(p => p.getState_PadNumber() === '1');
const padId = p1.getState_PrimitiveId ? p1.getState_PrimitiveId() : p1.primitiveId;
let modRes = null;
try { modRes = await eda.pcb_PrimitivePad.modify({ primitiveId: padId, net: 'GND' }); } catch(e) { modRes = 'ERR:' + String(e).slice(0,100); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w14', 2000, r));
const nets = await eda.pcb_Net.getAllNetsName();
// 复读焊盘 net
let netNow = null;
const pins2 = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(u1);
const p1b = (pins2||[]).find(p => p.getState_PadNumber() === '1');
try { netNow = p1b.getState_Net ? p1b.getState_Net() : JSON.stringify(Object.keys(p1b)).slice(0,200); } catch(e) { netNow = 'ERR' + String(e).slice(0,60); }
return { padId, modRes, nets, netNow };
