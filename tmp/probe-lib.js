const groups = await eda.lib_Device.batchSearchDevices({
  queries: [{ wd: 'TP4056 基础', limit: 3 }]
});
const g = groups.find(x => x.wd.includes('TP4056'));
if (!g) return { total: 0 };
return g.devices.map(d => ({ uuid: d.uuid, name: d.name, fp: d.footprint ? d.footprint.name : null, sym: d.symbol ? d.symbol.name : null, desc: d.description, other: d.otherProperty }));
