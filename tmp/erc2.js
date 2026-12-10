const violations = await eda.sch_Drc.check(true, false, true);
const codes = {};
for (const v of violations) {
  const k = (v.code || v.errorCode || JSON.stringify(Object.keys(v)));
  codes[k] = (codes[k] || 0) + 1;
}
return { count: violations.length, summary: codes, sample: violations.slice(0, 3) };
