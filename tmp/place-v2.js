
const LIB = "0819f05c4eef4c71ace90d822a990e87";
const P = [["J1","TYPE-C-31-M-12",120,600,180],["C1","CT41G-0805-2X1-50V-1uF-K(N)",330,520,0],["R1","RMC08055.1K1%N",330,700,0],["R2","RMC08055.1K1%N",330,740,0],["U1","TP4056-42-ESOP8",450,600,0],["C2","CT41G-0805-2X1-50V-1uF-K(N)",620,730,0],["R3","RMC08052.4K5%N",640,570,0],["R4","RC0805FR-13100RL",250,150,0],["C3","GCG21BR91H104KA03L",250,80,0],["TP1","RH-5014",120,180,0],["TP2","RH-5014",120,120,0],["U2","DW01A",450,150,0],["U3","FS8205A",650,150,0],["SW1","SS-12D10G3",850,150,0],["R5","0805W8F1003T5E (SMT业务专用)",520,300,0],["R6","AC0805JR-071M5L",600,250,0],["C6","CT41G-0805-2X1-50V-1uF-K(N)",700,320,0],["U4","TLC555QDRG4",700,450,0],["C4","GCG21BR91H104KA03L",790,320,0],["C5","GCG21BR91H104KA03L",790,250,0],["Q1","AO3400A",950,450,0],["R7","AC0805JR-0768RL",1000,380,0],["D1","KT-0805R",880,600,0],["D2","F5红光食人鱼",880,700,0],["R8","SYLE0805JN150RP",1000,600,0],["R9","SYLE0805JN150RP",1000,710,0]];
const N = {"+5V":[["J1","A4B9"],["J1","B4A9"],["C1","2"],["U1","4"],["U1","8"]],"GND":[["J1","A1B12"],["J1","B1A12"],["J1","1"],["J1","2"],["J1","3"],["J1","4"],["R1","2"],["R2","2"],["C1","1"],["U1","3"],["U1","9"],["U1","1"],["R3","2"],["C2","1"],["C3","1"],["U2","6"],["U2","2"],["U3","3"],["R7","2"],["C4","1"],["C5","1"],["C6","1"]],"CC1":[["J1","A5"],["R1","1"]],"CC2":[["J1","B5"],["R2","1"]],"PROG":[["U1","2"],["R3","1"]],"BATT":[["U1","5"],["C2","2"],["TP1","1"],["R4","1"],["SW1","1"]],"BAT_N":[["TP2","1"],["U3","1"]],"DW_VCC":[["R4","2"],["C3","2"],["U2","5"]],"DW_OD":[["U2","1"],["U3","4"]],"DW_OC":[["U2","3"],["U3","6"]],"SYS":[["SW1","2"],["U4","8"],["U4","4"],["R5","1"],["R8","2"],["R9","2"],["C4","2"]],"DIS":[["U4","7"],["R5","2"],["R6","1"]],"CAP":[["U4","6"],["U4","2"],["R6","2"],["C6","2"],["Q1","1"]],"CONT":[["U4","5"],["C5","2"]],"Q1S":[["Q1","2"],["R7","1"]],"LED_K":[["Q1","3"],["D1","2"],["D2","1"]],"D1A":[["D1","1"],["R8","1"]],"D2A":[["D2","3"],["R9","1"]]};
const STAG = {"J1:right":1,"U4:left":1,"U4:right":1,"U2:left":1,"U2:right":1,"U3:left":1,"U3:right":1,"SW1:left":1,"J1:left":1,"U1:right":1,"U1:left":1};
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch = schs[0];
// 删除旧页，重建新页
const oldPage = sch.page[0];
const del = await eda.dmt_Schematic.deleteSchematicPage(oldPage.uuid);
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const newPageUuid = await eda.dmt_Schematic.createSchematicPage(sch.uuid);
await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
const schs2 = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch2 = schs2.find(s => s.uuid === sch.uuid) || schs2[0];
const page = sch2.page[0];
if (page.name !== "P1") {
  await eda.dmt_Schematic.modifySchematicPageName({ projectId, schematicName: sch2.name, pageName: page.name, newPageName: "P1" });
  await eda.dmt_Project.waitForReady(undefined, 60000).catch(()=>{});
}
const schs3 = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch3 = schs3.find(s => s.uuid === sch.uuid) || schs3[0];
const page3 = (sch3.page || []).find(p => p.name === "P1") || sch3.page[0];
const identity = { projectId, schematicName: sch3.name, pageName: page3.name };
const res = { del, newPage: page3.name, placed: [], pinGeo: {}, stubs: 0, labels: 0, flags: 0, errors: [] };
const primIds = {};
for (const [des, name, x, y, rot] of P) {
  const r = await eda.sch_SourcePrimitiveComponent.add({ ...identity, libraryUuid: LIB, name, x, y, designator: des, rotation: rot });
  res.placed.push({ des, ok: r.ok, code: r.ok ? undefined : r.error.code });
  if (r.ok) primIds[des] = r.value.primitiveId;
  else res.errors.push("add " + des + ": " + r.error.code);
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
const pinByDes = {};
for (const [des] of P) {
  if (!primIds[des]) continue;
  const g = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: primIds[des] });
  if (g.ok) pinByDes[des] = g.value;
  else res.errors.push("pinGeo " + des + ": " + g.error.code);
}
// 引脚长度错开：按 (des, side) 分组计数
const sideSeq = {};
const donePts = new Set();
const dirOf = { left: [-1,0], right: [1,0], top: [0,1], bottom: [0,-1] };
for (const [net, pins] of Object.entries(N)) {
  for (const p of pins) {
    const des = p[0], pn = p[1];
    const geoList = pinByDes[des];
    if (!geoList) { res.errors.push("noGeo " + des); continue; }
    const sel = geoList.filter(g => String(g.pinNumber) === String(pn));
    if (!sel.length) { res.errors.push("noPin " + des + "." + pn); continue; }
    const g = sel[0];
    const ptKey = des + "@" + Math.round(g.x) + "," + Math.round(g.y);
    if (donePts.has(ptKey)) continue;
    donePts.add(ptKey);
    const [dx, dy] = dirOf[g.side] || [1,0];
    let len = 20;
    const sk = des + ":" + g.side;
    if (STAG[sk]) {
      sideSeq[sk] = (sideSeq[sk] || 0) + 1;
      len = 20 + 12 * ((sideSeq[sk] - 1) % 4);
    }
    const ex = g.x + dx * len, ey = g.y + dy * len;
    const w = await eda.sch_SourcePrimitiveWire.add({ ...identity, line: [[g.x, g.y], [ex, ey]], net });
    if (!w.ok) { res.errors.push("wire " + des + "." + pn + ": " + w.error.code); continue; }
    res.stubs++;
    if (net === "GND" && dy === -1) {
      const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({ ...identity, type: "Ground", net, x: ex, y: ey });
      f.ok ? res.flags++ : res.errors.push("flag " + des + ": " + f.error.code);
    } else if (net === "+5V" && dy === 1) {
      const f = await eda.sch_SourcePrimitiveComponent.addNetFlag({ ...identity, type: "Power", net, x: ex, y: ey });
      f.ok ? res.flags++ : res.errors.push("flag " + des + ": " + f.error.code);
    } else {
      const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...identity, net, x: ex, y: ey });
      l.ok ? res.labels++ : res.errors.push("label " + des + "." + pn + ": " + l.error.code);
    }
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(()=>{});
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(()=>{});
const violations = await eda.sch_Drc.check(true, false, true);
res.erc = Array.isArray(violations) ? violations.length : violations;
res.ercTypes = Array.isArray(violations) ? [...new Set(violations.map(v=>v.type))].join(",") : "";
res.ercRules = Array.isArray(violations) ? [...new Set(violations.map(v=>v.rule))].join(",") : "";
res.placedOk = res.placed.filter(p=>p.ok).length;
return res;