const items = await eda.lib_Device.search('TP4056', undefined, undefined, undefined, 2, 1);
const it = (items||[])[0];
return { keys: it ? Object.keys(it) : null, otherKeys: it && it.other ? Object.keys(it.other).slice(0,10) : null, supplier: it && ((it.otherProperty&&it.otherProperty['Supplier Part']) || (it.other&&it.other['Supplier Part'])) };
