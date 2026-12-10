const items = await eda.lib_Device.search('TP4056', undefined, undefined, undefined, 5, 1);
return (items || []).map(d => ({ uuid: d.uuid, name: d.name, fp: d.footprint ? d.footprint.name : null, sym: d.symbol ? d.symbol.name : null, desc: d.description ? d.description.slice(0,120) : null, other: d.otherProperty }));
