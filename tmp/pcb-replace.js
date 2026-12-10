const moves = { 'J1': [0, -680], 'R1': [-250, -640], 'R2': [250, -640], 'U2': [-180, -190], 'U3': [-180, -30], 'C3': [-300, -240], 'R9': [160, 460] };
const res = { moved: [], errors: [] };
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
for (const id of ids) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  const des = c.getState_Designator();
  if (moves[des]) {
    c.setState_X(moves[des][0]); c.setState_Y(moves[des][1]);
    await c.done();
    res.moved.push(des);
  }
}
await eda.pcb_Document.save();
return res;
