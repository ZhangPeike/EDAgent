const out = { verify: [], search: [] };
for (const c of ['C2295','C229151','C16581','C141772','C161112']) {
  try {
    const d = await eda.lib_Device.getByLcscIds(c);
    const o = d && d.otherProperty || {};
    out.verify.push({ c, nm: o['LCSC Part Name'], mfr: o['Manufacturer Part'], cls: o['JLCPCB Part Class'], fp: d.footprint && d.footprint.name, sym: d.symbol && d.symbol.name });
  } catch (e) { out.verify.push({ c, error: e.message.slice(0,100) }); }
}
for (const wd of ['SS-12D10','圆头 红光','LED 5mm','红光 5MM 直插','5mm 红色指示灯']) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 8, 1);
    out.search.push({ wd, items: (items||[]).map(d => ({
      c: d.supplierId || (d.otherProperty && d.otherProperty['Supplier Part']),
      nm: d.otherProperty && (d.otherProperty['LCSC Part Name'] || '').slice(0,42),
      mfr: d.otherProperty && (d.otherProperty['Manufacturer Part']||'').slice(0,26),
      fp: d.footprint && d.footprint.name })) });
  } catch (e) { out.search.push({ wd, error: e.message.slice(0,100) }); }
}
return out;
