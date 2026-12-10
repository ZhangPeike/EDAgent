const words = ['TP4056','DW01A','DW01-G','FS8205A','TLC555','NE555','AO3400A','TYPE-C-31-M-12',
  'MSK-12C02','拨动开关 SMD','0805红','LED-TH_F5','5mm 红光',
  '5.1K 0805','2.4K 0805','100K 0805','1.5M 0805','68R 0805','150R 0805','100R 0805','1uF 0805','100nF 0805'];
const out = [];
for (const wd of words) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 5, 1);
    out.push({ wd, items: (items||[]).map(d => ({
      c: d.supplierId || (d.otherProperty && d.otherProperty['Supplier Part']),
      cls: d.otherProperty && d.otherProperty['JLCPCB Part Class'],
      nm: d.otherProperty && (d.otherProperty['LCSC Part Name'] || '').slice(0,46),
      mfr: d.manufacturer,
      fp: d.footprint && d.footprint.name
    })) });
  } catch (e) { out.push({ wd, error: e.message }); }
}
return out;
