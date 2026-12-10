const violations = await eda.sch_Drc.check(true, false, true);
const pick = {};
for (const v of (violations||[])) {
  if (['MISSDEVICE','MISSFOOTPRINT','CHECKFLOATPIN'].includes(v.rule)) {
    (pick[v.rule] = pick[v.rule] || []).push((v.primitives||[]).map(p => p.name || p.primitiveId).join(","));
  }
}
return pick;
