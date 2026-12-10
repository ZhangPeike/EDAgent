const details = await eda.pcb_Drc.check(true, false, true);
const cats = (details||[]).map(d => ({
  type: d.type || d.errorType,
  count: (d.list || d.children || d.errors || []).length,
  sample: (d.list || d.children || d.errors || []).slice(0,2).map(x=>JSON.stringify(x).slice(0,140))
}));
const passed = await eda.pcb_Drc.check(true, false, false);
return { passed, cats };
