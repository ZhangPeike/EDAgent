const targets = [
  { key:'U1', wd:'TP4056-42-ESOP8', c:'C16581' },
  { key:'U2', wd:'DW01A', c:'C2927799' },
  { key:'U3', wd:'FS8205A', c:'C2830320' },
  { key:'U4', wd:'TLC555QDRG4', c:'C7707' },
  { key:'Q1', wd:'AO3400A', c:'C20917' },
  { key:'J1', wd:'TYPE-C-31-M-12', c:'C165948' },
  { key:'SW1', wd:'SS-12D10G3', c:'C5146653' },
  { key:'D1', wd:'KT-0805R', c:'C2295' },
  { key:'R1', wd:'RMC08055.1K1%N', c:'C269748' },
  { key:'R3', wd:'RMC08052.4K5%N', c:'C325860' },
  { key:'R4', wd:'RC0805FR-13100RL', c:'C4046643' },
  { key:'R5', wd:'0805W8F1003T5E', c:'C17407' },
  { key:'R6', wd:'AC0805JR-071M5L', c:'C229151' },
  { key:'R7', wd:'AC0805JR-0768RL', c:'C229241' },
  { key:'R8', wd:'SYLE0805JN150RP', c:'C380887' },
  { key:'C1', wd:'CT41G-0805-2X1-50V-1uF-K', c:'C141772' },
  { key:'C3', wd:'GCG21BR91H104KA03L', c:'C161112' },
  { key:'D2', wd:'F5红光食人鱼', c:'C10500' }
];
const out = [];
for (const t of targets) {
  try {
    const items = await eda.lib_Device.search(t.wd, undefined, undefined, undefined, 10, 1);
    const hit = (items||[]).find(d => (d.supplierId || (d.otherProperty&&d.otherProperty['Supplier Part'])) === t.c);
    if (!hit) { out.push({ key: t.key, miss: true }); continue; }
    out.push({ key: t.key, devUuid: hit.uuid, libUuid: hit.libraryUuid, symUuid: hit.symbol && hit.symbol.uuid, symLib: hit.symbol && hit.symbol.libraryUuid, fpUuid: hit.footprint && hit.footprint.uuid });
  } catch (e) { out.push({ key: t.key, error: e.message.slice(0,100) }); }
}
return out;
