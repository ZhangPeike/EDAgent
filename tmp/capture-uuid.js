const targets = [
  { key:'U1', c:'C16581', wd:'TP4056-42-ESOP8' },
  { key:'U2', c:'C2927799', wd:'DW01A' },
  { key:'U3', c:'C2830320', wd:'FS8205A' },
  { key:'U4', c:'C7707', wd:'TLC555QDRG4' },
  { key:'Q1', c:'C20917', wd:'AO3400A' },
  { key:'J1', c:'C165948', wd:'TYPE-C-31-M-12' },
  { key:'SW1', c:'C5146653', wd:'SS-12D10G3' },
  { key:'D1', c:'C2295', wd:'KT-0805R' },
  { key:'R1', c:'C269748', wd:'RMC08055.1K1%N' },
  { key:'R3', c:'C325860', wd:'RMC08052.4K5%N' },
  { key:'R4', c:'C4046643', wd:'RC0805FR-13100RL' },
  { key:'R5', c:'C17407', wd:'0805W8F1003T5E' },
  { key:'R6', c:'C229151', wd:'AC0805JR-071M5L' },
  { key:'R7', c:'C229241', wd:'AC0805JR-0768RL' },
  { key:'R8', c:'C380887', wd:'SYLE0805JN150RP' },
  { key:'C1', c:'C141772', wd:'CT41G-0805-2X1-50V-1uF-K' },
  { key:'C3', c:'C161112', wd:'GCG21BR91H104KA03L' },
  { key:'D2', c:'C10500', wd:'F5红光食人鱼' }
];
const out = [];
for (const t of targets) {
  try {
    const items = await eda.lib_Device.search(t.wd, undefined, undefined, undefined, 10, 1);
    const hit = (items||[]).find(d => (d.supplierId || (d.otherProperty&&d.otherProperty['Supplier Part'])) === t.c)
      || (items||[]).find(d => (d.otherProperty&&d.otherProperty['Manufacturer Part']||'').indexOf(t.wd.split(' ')[0]) === 0 && (d.supplierId||'').indexOf('C99') !== 0);
    if (!hit) { out.push({ key: t.key, c: t.c, miss: true }); continue; }
    out.push({ key: t.key, c: t.c, devUuid: hit.uuid, name: hit.name,
      sym: hit.symbol, fp: hit.footprint, m3d: hit.model3D });
  } catch (e) { out.push({ key: t.key, c: t.c, error: e.message.slice(0,100) }); }
}
return out;
