const words = [
  'TP4056 基础', 'DW01A 基础', 'FS8205A 基础', 'TLC555 基础', 'AO3400A 基础',
  'TYPE-C-31-M-12', 'TYPE-C 母座 16P 卧贴', 'MSK-12C02 基础',
  '红色LED 0805 基础', '红色LED 5mm 直插',
  '5.1K 0805 基础', '2.4K 0805 基础', '100K 0805 基础', '1.5M 0805 基础',
  '68R 0805 基础', '150R 0805 基础', '100R 0805 基础',
  '1uF 0805 基础', '100nF 0805 基础'
];
const out = [];
for (const wd of words) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 4, 1);
    out.push({ wd, items: (items || []).map(d => ({
      uuid: d.uuid,
      c: d.other && d.other['Supplier Part'],
      cls: d.other && d.other['JLCPCB Part Class'],
      nm: d.other && d.other['LCSC Part Name'],
      mfr: d.other && d.other['Manufacturer Part'],
      fp: d.footprint ? d.footprint.name : null,
      symUuid: d.symbol ? d.symbol.uuid : null,
      fpUuid: d.footprint ? d.footprint.uuid : null,
      ds: d.other && d.other['Datasheet']
    })) });
  } catch (e) {
    out.push({ wd, error: e.message });
  }
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('gap-' + Math.random(), 250, r));
}
return out;
