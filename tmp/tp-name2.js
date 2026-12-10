const items = await eda.lib_Device.search('C5277090', undefined, undefined, undefined, 10, 1);
const byId = await eda.lib_Device.getByLcscIds('C5277090');
return { search: (items||[]).map(d => ({ name: d.name, c: d.supplierId, uuid: d.uuid, lib: d.libraryUuid, fp: d.footprint && d.footprint.name, sym: d.symbol && d.symbol.uuid })), byId: byId ? { name: byId.name, uuid: byId.uuid, lib: byId.libraryUuid, fp: byId.footprint && byId.footprint.name, sym: byId.symbol && byId.symbol.uuid } : null };
