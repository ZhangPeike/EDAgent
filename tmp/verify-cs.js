const cands = ['C381337','C14207','C16064','C20917','C165948','C319500','C72043','C965799',
  'C1546','C15850','C17407','C229241','C380887','C4046643','C269736','C325860','C7707','C2927799','C2830320','C700953','C100358'];
const out = [];
for (const c of cands) {
  try {
    const d = await eda.lib_Device.getByLcscIds(c);
    if (!d) { out.push({ c, miss: true }); continue; }
    const o = d.otherProperty || {};
    out.push({ c, name: d.name, nm: o['LCSC Part Name'], cls: o['JLCPCB Part Class'], stock: o['Stock'], fp: d.footprint && d.footprint.name, sym: d.symbol && d.symbol.name, mfr: o['Manufacturer Part'] });
  } catch (e) { out.push({ c, error: e.message.slice(0,120) }); }
}
return out;
