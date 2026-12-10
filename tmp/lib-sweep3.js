const words = ['TP4056ESOP8','TP4056 拓微','TP4056 ESOP','发光二极管 红 0805','贴片LED 红色 0805',
  '红光 LED 5mm 直插','5MM发光二极管 红','贴片拨动开关','SK-12D02','1.5MΩ 0805','1M5 0805','电阻 1.5M 0805'];
const out = [];
for (const wd of words) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 6, 1);
    out.push({ wd, items: (items||[]).map(d => ({
      c: d.supplierId || (d.otherProperty && d.otherProperty['Supplier Part']),
      nm: d.otherProperty && (d.otherProperty['LCSC Part Name'] || '').slice(0,42),
      mfr: d.otherProperty && (d.otherProperty['Manufacturer Part']||'').slice(0,30),
      fp: d.footprint && d.footprint.name
    })) });
  } catch (e) { out.push({ wd, error: e.message.slice(0,100) }); }
}
return out;
