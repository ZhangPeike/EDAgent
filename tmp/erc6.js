const violations = await eda.sch_Drc.check(true, false, true);
return (violations||[]).map(v => ({ rule: v.rule, names: (v.primitives||[]).map(p => p.name || p.primitiveId).join(",") }));
