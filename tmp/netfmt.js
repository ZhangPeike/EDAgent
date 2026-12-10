const out = {};
for (const t of ['Protel2', 'PROTEL2', 'JLCEDA', 'EasyEDA']) {
  try { const v = await eda.pcb_Net.getNetlist(t); out[t] = String(v).slice(0, 120); } catch (e) { out[t] = 'ERR:' + String(e).slice(0, 80); }
}
return out;
