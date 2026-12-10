const items = await eda.lib_Device.search('测试点 焊盘', undefined, undefined, undefined, 8, 1);
return (items||[]).filter(d => d.supplierId === 'C5277090').map(d => ({ name: d.name, uuid: d.uuid, lib: d.libraryUuid, fp: d.footprint && d.footprint.name, sym: d.symbol && d.symbol.uuid }));
