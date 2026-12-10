const res = { steps: [], errors: [] };
const circleArgs = (() => {
  const pts = [];
  const N = 72, R = 875;
  for (let i = 0; i <= N; i++) {
    const a = (i / N) * Math.PI * 2;
    pts.push(Math.round(R * Math.cos(a)), Math.round(R * Math.sin(a)));
  }
  const args = [pts[0], pts[1]];
  for (let i = 2; i < pts.length; i += 2) args.push("L", pts[i], pts[i + 1]);
  return args;
})();
const poly = eda.pcb_MathPolygon.createPolygon(circleArgs);
const p1 = await eda.pcb_PrimitivePour.create("GND", 2, poly, "solid", false, "GND-Bottom", 0, 10, false);
p1 ? res.steps.push({ bottom: p1.getState_PourName ? p1.getState_PourName() : "ok" }) : res.errors.push("bottom pour");
const p2 = await eda.pcb_PrimitivePour.create("GND", 1, poly, "solid", false, "GND-Top", 0, 10, false);
p2 ? res.steps.push({ top: p2.getState_PourName ? p2.getState_PourName() : "ok" }) : res.errors.push("top pour");
const rb = await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
res.steps.push({ rebuild: rb === true || (rb && rb.ok) });
await new Promise(r => eda.sys_Timer.setTimeoutTimer("w18", 5000, r));
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer("w19", 3000, r));
const rats = await eda.pcb_Document.getRatlines();
res.ratsLeft = (rats.items || []).map(r => r.net);
return res;