const nl = "[\nC1\nC0805\nC1\n]\n\n[\nC2\nC0805\nC2\n]\n\n[\nC3\nC0805\nC3\n]\n\n[\nC4\nC0805\nC4\n]\n\n[\nC5\nC0805\nC5\n]\n\n[\nC6\nC0805\nC6\n]\n\n[\nR1\nR0805\nR1\n]\n\n[\nR2\nR0805\nR2\n]\n\n[\nR3\nR0805\nR3\n]\n\n[\nR4\nR0805\nR4\n]\n\n[\nR5\nR0805\nR5\n]\n\n[\nR6\nR0805\nR6\n]\n\n[\nR7\nR0805\nR7\n]\n\n[\nR8\nR0805\nR8\n]\n\n[\nR9\nR0805\nR9\n]\n\n[\nU1\nESOP-8\nU1\n]\n\n[\nU2\nSOT-23-6\nU2\n]\n\n[\nU3\nSOT-23-6\nU3\n]\n\n[\nU4\nSOIC-8\nU4\n]\n\n[\nQ1\nSOT-23-3\nQ1\n]\n\n[\nJ1\nUSB-C-SMD\nJ1\n]\n\n[\nSW1\nSW-TH\nSW1\n]\n\n[\nD1\nLED0805\nD1\n]\n\n[\nD2\nLED-TH-F5\nD2\n]\n\n[\nTP1\nTESTPOINT\nTP1\n]\n\n[\nTP2\nTESTPOINT\nTP2\n]\n\n(\n+5V\nJ1 A4B9\nJ1 B4A9\nC1 2\nU1 4\nU1 8\n)\n\n(\nGND\nJ1 A1B12\nJ1 B1A12\nJ1 1\nJ1 2\nJ1 3\nJ1 4\nR1 2\nR2 2\nC1 1\nU1 3\nU1 9\nU1 1\nR3 2\nC2 1\nC3 1\nU2 6\nU2 2\nU3 3\nR7 2\nC4 1\nC5 1\nC6 1\n)\n\n(\nCC1\nJ1 A5\nR1 1\n)\n\n(\nCC2\nJ1 B5\nR2 1\n)\n\n(\nPROG\nU1 2\nR3 1\n)\n\n(\nBATT\nU1 5\nC2 2\nTP1 1\nR4 1\nSW1 1\n)\n\n(\nBAT_N\nTP2 1\nU3 1\n)\n\n(\nDW_VCC\nR4 2\nC3 2\nU2 5\n)\n\n(\nDW_OD\nU2 1\nU3 4\n)\n\n(\nDW_OC\nU2 3\nU3 6\n)\n\n(\nSYS\nSW1 2\nU4 8\nU4 4\nR5 1\nR8 2\nR9 2\nC4 2\n)\n\n(\nDIS\nU4 7\nR5 2\nR6 1\n)\n\n(\nCAP\nU4 6\nU4 2\nR6 2\nC6 2\nQ1 1\n)\n\n(\nCONT\nU4 5\nC5 2\n)\n\n(\nQ1S\nQ1 2\nR7 1\n)\n\n(\nLED_K\nQ1 3\nD1 2\nD2 1\nD2 2\n)\n\n(\nD1A\nD1 1\nR8 1\n)\n\n(\nD2A\nD2 3\nD2 4\nR9 1\n)\n\n";
const res = { errors: [], steps: [] };
// 1) 位置微调：J1 贴边 (0,-790)，D1 → (200,600)
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
for (const id of ids) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  const des = c.getState_Designator();
  if (des === "J1") { c.setState_X(0); c.setState_Y(-790); await c.done(); res.steps.push("J1 moved"); }
  if (des === "D1") { c.setState_X(200); c.setState_Y(600); await c.done(); res.steps.push("D1 moved"); }
}
// 2) 写网表（Protel2）
const ok = await eda.pcb_Net.setNetlist("Protel2", nl);
res.steps.push({ setNetlist: ok });
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer("w12", 3000, r));
// 3) 验证
const netNames = await eda.pcb_Net.getAllNetsName();
res.netNames = netNames;
const ids2 = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
let padSample = null;
for (const id of ids2) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  if (c.getState_Designator() === "U1") {
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    padSample = (pins||[]).map(p => p.getState_PadNumber ? p.getState_PadNumber() + "=" + (p.getState_Net ? p.getState_Net() : (p.net || "?")) : "?").join(" ");
  }
}
res.padSample = padSample;
return res;