const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const schs1 = await eda.dmt_Schematic.getAllSchematicsInfo();
const sch1 = schs1[0];
const page1 = (sch1.page || []).find(p => p.name === "P1") || sch1.page[0];
const identity = { projectId, schematicName: sch1.name, pageName: page1.name };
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