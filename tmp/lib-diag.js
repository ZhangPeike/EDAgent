const words = ['TP4056','DW01A','DW01','FS8205A','TLC555','AO3400A','MSK-12C02','TYPE-C-31-M-12',
  '0805红','LED 0805 red','LED-0805-R','5.1K 0805','5.1kΩ 0805','1uF 0805','100nF 0805','5mm 红色LED','5mm 红光','拨动开关'];
const out = [];
for (const wd of words) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 3, 1);
    out.push({ wd, n: (items||[]).length,
      items: (items||[]).map(d => ({ c: d.other && d.other['Supplier Part'], cls: d.other && d.other['JLCPCB Part Class'], nm: (d.other && d.other['LCSC Part Name']||'').slice(0,40), fp: d.footprint && d.footprint.name })) });
  } catch (e) { out.push({ wd, error: e.message }); }
}
return out;
