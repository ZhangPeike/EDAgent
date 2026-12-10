const out = { final: [], led5: [] };
const cs = ['C16581','C2927799','C2830320','C7707','C20917','C165948','C5146653','C2295',
  'C269748','C325860','C4046643','C17407','C229151','C229241','C380887','C141772','C161112','C10500'];
for (const c of cs) {
  try {
    const d = await eda.lib_Device.getByLcscIds(c);
    if (!d) { out.final.push({ c, miss: true }); continue; }
    const o = d.otherProperty || {};
    out.final.push({ c, nm: o['LCSC Part Name'], mfr: o['Manufacturer Part'], cls: o['JLCPCB Part Class'],
      fp: d.footprint ? { name: d.footprint.name, uuid: d.footprint.uuid } : null,
      sym: d.symbol ? { name: d.symbol.name, uuid: d.symbol.uuid } : null,
      devUuid: d.uuid, ds: o['Datasheet'] });
  } catch (e) { out.final.push({ c, error: e.message.slice(0,120) }); }
}
for (const wd of ['5mm红灯','F5 红','发光二极管 5mm 红','直插 红色 灯珠']) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 8, 1);
    const real = (items||[]).filter(d => { const c = d.supplierId || (d.otherProperty&&d.otherProperty['Supplier Part']) || ''; return c && !c.startsWith('C99'); });
    out.led5.push({ wd, items: real.map(d => ({ c: d.supplierId || d.otherProperty['Supplier Part'],
      nm: (d.otherProperty['LCSC Part Name']||'').slice(0,40), fp: d.footprint && d.footprint.name })) });
  } catch (e) { out.led5.push({ wd, error: e.message.slice(0,100) }); }
}
return out;
