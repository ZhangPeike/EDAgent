const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const out = [];
for (const des of ['U2','U3','U4','Q1','J1','U1','SW1','D1','D2']) {
  for (const id of ids) {
    const c = await eda.pcb_PrimitiveComponent.get(id);
    if (c.getState_Designator() !== des) continue;
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    out.push({ des, pads: (pins||[]).map(p => ({ n: p.getState_PadNumber(), x: Math.round(p.getState_X()*10)/10, y: Math.round(p.getState_Y()*10)/10, net: p.getState_Net() || '' })) });
    break;
  }
}
return out;
