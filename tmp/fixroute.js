const res = { tracks: 0, vias: 0, errors: [] };
// 过孔（孔12/外24，与自动布线一致）
const V = [
  ['DW_OD', -217.4, -285.2], ['DW_OD', -233.1, -62.6],
  ['CC1', -219.4, -560], ['CC1', -49.2, -692.6],
  ['+5V', -280.6, -490], ['+5V', -225, -305.5]
];
for (const [net, x, y] of V) {
  const v = await eda.pcb_PrimitiveVia.create(net, x, y, 12, 24);
  v ? res.vias++ : res.errors.push('via ' + net + '@' + x + ',' + y);
}
// 走线
const T = [
  // DW_OC 顶层
  ['DW_OC', 1, -142.6, -285.2, -142.6, -330, 10],
  ['DW_OC', 1, -142.6, -330, -260, -330, 10],
  ['DW_OC', 1, -260, -330, -260, -137.4, 10],
  ['DW_OC', 1, -260, -137.4, -233.1, -137.4, 10],
  // DW_OD 底层
  ['DW_OD', 2, -217.4, -285.2, -217.4, -320, 10],
  ['DW_OD', 2, -217.4, -320, -110, -320, 10],
  ['DW_OD', 2, -110, -320, -110, -62.6, 10],
  ['DW_OD', 2, -110, -62.6, -233.1, -62.6, 10],
  // CC1 底层
  ['CC1', 2, -219.4, -560, -210, -560, 10],
  ['CC1', 2, -210, -560, -210, -590, 10],
  ['CC1', 2, -210, -590, -49.2, -590, 10],
  ['CC1', 2, -49.2, -590, -49.2, -692.6, 10],
  // +5V 底层 w32
  ['+5V', 2, -280.6, -490, -215, -490, 32],
  ['+5V', 2, -215, -490, -215, -305.5, 32],
  ['+5V', 2, -215, -305.5, -225, -305.5, 32]
];
for (const [net, layer, x1, y1, x2, y2, w] of T) {
  const l = await eda.pcb_PrimitiveLine.create(net, layer, x1, y1, x2, y2, w, false);
  l ? res.tracks++ : res.errors.push('line ' + net + ' ' + x1 + ',' + y1);
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w17', 3000, r));
const rats = await eda.pcb_Document.getRatlines();
res.ratsLeft = (rats.items || []).map(r => r.net);
return res;
