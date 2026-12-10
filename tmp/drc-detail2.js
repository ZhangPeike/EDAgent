const details = await eda.pcb_Drc.check(true, false, true);
const out = [];
let total = 0;
for (const cat of (details||[])) {
  for (const grp of (cat.list || [])) {
    for (const e of (grp.list || [])) {
      total++;
      const pos = o => o && (o.centerX !== undefined ? [o.centerX, o.centerY] : (o.startX !== undefined ? [o.startX, o.startY] : (o.x !== undefined ? [o.x, o.y] : null)));
      out.push({ g: grp.name, e: e.errorType, net: e.net, o1: pos(e.obj1), o2: pos(e.obj2),
        n1: e.obj1 && (e.obj1.netName || e.obj1.net || (e.obj1.suffix||'')), n2: e.obj2 && (e.obj2.netName || e.obj2.net || (e.obj2.suffix||'')),
        val: e.actualValue !== undefined ? e.actualValue : (e.value !== undefined ? e.value : null),
        exp: e.expectValue !== undefined ? e.expectValue : (e.ruleValue !== undefined ? e.ruleValue : null) });
    }
  }
}
return { total, out: out.slice(0, 40) };
