const details = await eda.pcb_Drc.check(true, false, true);
const out = [];
for (const cat of (details||[])) {
  const list = cat.list || cat.children || cat.errors || [];
  for (const e of list) {
    out.push({
      cat: cat.name,
      type: e.errorType,
      rule: e.ruleName,
      obj: e.obj1 ? { t: e.obj1.typeName, net: e.obj1.netName || e.obj1.net, x: e.obj1.centerX !== undefined ? e.obj1.centerX : (e.obj1.startX !== undefined ? e.obj1.startX : e.obj1.x), y: e.obj1.centerY !== undefined ? e.obj1.centerY : (e.obj1.startY !== undefined ? e.obj1.startY : e.obj1.y) } : null,
      obj2: e.obj2 ? { t: e.obj2.typeName, net: e.obj2.netName || e.obj2.net, x: e.obj2.centerX !== undefined ? e.obj2.centerX : (e.obj2.startX !== undefined ? e.obj2.startX : e.obj2.x), y: e.obj2.centerY !== undefined ? e.obj2.centerY : (e.obj2.startY !== undefined ? e.obj2.startY : e.obj2.y) } : null,
      raw: JSON.stringify(e).slice(0, 300)
    });
  }
}
return out;
