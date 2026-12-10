const violations = await eda.sch_Drc.check(true, false, true);
const names = violations.map(v => (v.primitives||[]).map(p=>p.name).join(','));
const uniq = [...new Set(names)];
return { count: violations.length, uniqNames: uniq };
