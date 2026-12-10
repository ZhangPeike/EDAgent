const out = { verify: [], search: [] };
for (const c of ['C2286','C74441','C965807','C22435662','C495944','C16581']) {
  try {
    const d = await eda.lib_Device.getByLcscIds(c);
    if (!d) { out.verify.push({ c, miss: true }); continue; }
    const o = d.otherProperty || {};
    out.verify.push({ c, nm: o['LCSC Part Name'], mfr: o['Manufacturer Part'], cls: o['JLCPCB Part Class'], fp: d.footprint && d.footprint.name });
  } catch (e) { out.verify.push({ c, error: e.message.slice(0,100) }); }
}
for (const wd of ['KT-0805R','0805SR','草帽红光 5mm','5mm红光扩散','直插LED 红色 5mm']) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 6, 1);
    out.search.push({ wd, items: (items||[]).map(d => ({
      c: d.supplierId || (d.otherProperty && d.otherProperty['Supplier Part']),
      nm: d.otherProperty && (d.otherProperty['LCSC Part Name'] || '').slice(0,42),
      mfr: d.otherProperty && (d.otherProperty['Manufacturer Part']||'').slice(0,26),
      fp: d.footprint && d.footprint.name })) });
  } catch (e) { out.search.push({ wd, error: e.message.slice(0,100) }); }
}
return out;
