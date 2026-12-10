const LIB = "0819f05c4eef4c71ace90d822a990e87";
const C = [["J1","74d31c19993b4b9581f3175a7da4b280",0,-760,0],["R1","0ccaeef8c1ae431098ad1a57e2f5f352",-180,-560,0],["R2","0ccaeef8c1ae431098ad1a57e2f5f352",180,-560,0],["U1","030d737ed3ea4c3ba2427a65e1c362f7",-150,-420,0],["C1","38a2a254e816493eaf107e20ba91efc0",-320,-490,0],["C2","38a2a254e816493eaf107e20ba91efc0",30,-540,0],["R3","9c43490d67d94a089bb110eed856be26",-320,-360,0],["TP1","07ba8f13e1bc420fa7c8bdefce088cf6",-480,-380,0],["TP2","07ba8f13e1bc420fa7c8bdefce088cf6",-480,-500,0],["R4","cdc3529924f342f6b70a2bd9cf221713",-450,-250,0],["C3","70e92db2fad543578a5ffbd366bb0c61",-320,-240,0],["U2","63854695116349d88df1336b353513c8",-180,-240,0],["U3","8e993e704d0040e682fc7b5b2230276d",-180,-100,0],["SW1","27102cde5f2d4352ab324edccb5b8450",520,-250,0],["U4","d735d44743904633b4aa349f9c934899",150,150,0],["R5","cc23429f5a564cbea3eb53750a9d4ee2",-50,320,0],["R6","e320488a0a334cf8a7d6eba36a49200d",150,380,0],["C6","38a2a254e816493eaf107e20ba91efc0",350,320,0],["C4","70e92db2fad543578a5ffbd366bb0c61",-80,30,0],["C5","70e92db2fad543578a5ffbd366bb0c61",390,100,0],["Q1","ce3bf8afe66241198c3f6478c6919622",380,-100,0],["R7","2a1905bb5ac542d7ace104c604ae6180",540,-60,0],["D1","1d7a0591eee2425b90fe439ede815318",0,480,0],["D2","26bc2c98680b49abb330d5bcc719089e",0,570,0],["R8","07f6dfec014d41aa983f92b8aee1f2c9",-160,420,0],["R9","07f6dfec014d41aa983f92b8aee1f2c9",160,420,0]];
const res = { outline: [], comps: [], errors: [] };
// 1) 找默认板框并删除（layer 11）
const prims = await eda.pcb_Document.getPrimitivesInRegion(-20000, 20000, 20000, -20000, false);
const outlineIds = [];
for (const p of (prims||[])) {
  let layer = null, id = null, type = null;
  try { layer = p.getState_Layer(); id = p.getState_PrimitiveId(); type = p.getState_PrimitiveType ? p.getState_PrimitiveType() : ""; } catch(e) {}
  if (layer === 11 && id) outlineIds.push(id);
}
if (outlineIds.length) {
  const d = await eda.pcb_PrimitivePolyline.delete(outlineIds).catch(e=>({ok:false}));
  res.outline.push({ removedDefault: outlineIds.length, ok: d.ok !== false });
}
// 2) 圆形板框 Ø45mm (r=885.8mil) 72 段 + 钥匙孔 Ø3mm (r=59) 24 段 @ (0,780)
const pts = [];
const N = 72, R = 885.8;
for (let i = 0; i <= N; i++) {
  const a = (i / N) * Math.PI * 2;
  pts.push(Math.round(R * Math.cos(a)), Math.round(R * Math.sin(a)));
}
const polyArgs = [pts[0], pts[1]];
for (let i = 2; i < pts.length; i += 2) polyArgs.push("L", pts[i], pts[i + 1]);
const circle = eda.pcb_MathPolygon.createPolygon(polyArgs);
const c1 = await eda.pcb_PrimitivePolyline.create("", 11, circle, 10, false);
res.outline.push({ circle: c1.ok !== false, id: c1.getState_PrimitiveId ? c1.getState_PrimitiveId() : "?" });
const hp = [];
const M = 24, RH = 59, HY = 780;
for (let i = 0; i <= M; i++) {
  const a = (i / M) * Math.PI * 2;
  hp.push(Math.round(RH * Math.cos(a)), Math.round(HY + RH * Math.sin(a)));
}
const holeArgs = [hp[0], hp[1]];
for (let i = 2; i < hp.length; i += 2) holeArgs.push("L", hp[i], hp[i + 1]);
const hole = eda.pcb_MathPolygon.createPolygon(holeArgs);
const c2 = await eda.pcb_PrimitivePolyline.create("", 11, hole, 10, false);
res.outline.push({ hole: c2.ok !== false, id: c2.getState_PrimitiveId ? c2.getState_PrimitiveId() : "?" });
// 3) 创建器件
for (const [des, uuid, x, y, rot] of C) {
  try {
    const comp = await eda.pcb_PrimitiveComponent.create({ libraryUuid: LIB, uuid }, 1, x, y, rot, false);
    if (comp.setState_Designator) comp.setState_Designator(des);
    if (comp.done) await comp.done();
    res.comps.push({ des, ok: true, id: comp.getState_PrimitiveId ? comp.getState_PrimitiveId().slice(0,10) : "?", x: comp.getState_X(), y: comp.getState_Y(), desState: comp.getState_Designator() });
  } catch (e) {
    res.comps.push({ des, ok: false });
    res.errors.push("create " + des + ": " + String(e).slice(0, 120));
  }
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer("w11", 3000, r));
return res;