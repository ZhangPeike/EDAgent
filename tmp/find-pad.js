const out = [];
for (const wd of ['测试点 焊盘', 'TP 测试点', '焊盘 PAD', '电池焊盘']) {
  try {
    const items = await eda.lib_Device.search(wd, undefined, undefined, undefined, 8, 1);
    out.push({ wd, items: (items||[]).filter(d=>!(d.supplierId||'C99').startsWith('C99')).map(d => ({
      c: d.supplierId, nm: (d.otherProperty['LCSC Part Name']||'').slice(0,36), fp: d.footprint && d.footprint.name, devUuid: d.uuid, lib: d.libraryUuid })) });
  } catch (e) { out.push({ wd, error: e.message.slice(0,80) }); }
}
return out;
