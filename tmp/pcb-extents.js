const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const out = [];
for (const id of ids) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  const des = c.getState_Designator();
  const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, padNames = [];
  for (const p of (pins||[])) {
    const st = p.getState ? p : p;
    const x = st.getState_X ? st.getState_X() : st.x, y = st.getState_Y ? st.getState_Y() : st.y;
    padNames.push(st.getState_PadNumber ? st.getState_PadNumber() : st.padNumber);
    minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y);
  }
  out.push({ des, x: c.getState_X(), y: c.getState_Y(), rot: c.getState_Rotation(),
    bbox: [Math.round(minX), Math.round(minY), Math.round(maxX), Math.round(maxY)], pads: padNames.join("|") });
}
return out;
