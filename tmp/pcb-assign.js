const MAP = {"J1":{"1":"GND","2":"GND","3":"GND","4":"GND","A4B9":"+5V","B4A9":"+5V","A1B12":"GND","B1A12":"GND","A5":"CC1","B5":"CC2"},"C1":{"1":"GND","2":"+5V"},"U1":{"1":"GND","2":"PROG","3":"GND","4":"+5V","5":"BATT","8":"+5V","9":"GND"},"R1":{"1":"CC1","2":"GND"},"R2":{"1":"CC2","2":"GND"},"R3":{"1":"PROG","2":"GND"},"C2":{"1":"GND","2":"BATT"},"C3":{"1":"GND","2":"DW_VCC"},"U2":{"1":"DW_OD","2":"GND","3":"DW_OC","5":"DW_VCC","6":"GND"},"U3":{"1":"BAT_N","3":"GND","4":"DW_OD","6":"DW_OC"},"R7":{"1":"Q1S","2":"GND"},"C4":{"1":"GND","2":"SYS"},"C5":{"1":"GND","2":"CONT"},"C6":{"1":"GND","2":"CAP"},"TP1":{"1":"BATT"},"R4":{"1":"BATT","2":"DW_VCC"},"SW1":{"1":"BATT","2":"SYS"},"TP2":{"1":"BAT_N"},"U4":{"2":"CAP","4":"SYS","5":"CONT","6":"CAP","7":"DIS","8":"SYS"},"R5":{"1":"SYS","2":"DIS"},"R8":{"1":"D1A","2":"SYS"},"R9":{"1":"D2A","2":"SYS"},"R6":{"1":"DIS","2":"CAP"},"Q1":{"1":"CAP","2":"Q1S","3":"LED_K"},"D1":{"1":"D1A","2":"LED_K"},"D2":{"1":"LED_K","2":"LED_K","3":"D2A","4":"D2A"}};
const res = { assigned: 0, errors: [], perNet: {} };
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
for (const id of ids) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  const des = c.getState_Designator();
  const want = MAP[des] || {};
  const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  for (const p of (pins||[])) {
    const pn = p.getState_PadNumber();
    const net = want[pn];
    if (!net) continue;
    const padId = p.getState_PrimitiveId();
    const m = await eda.pcb_PrimitivePad.modify(padId, { net });
    if (m) { res.assigned++; res.perNet[net] = (res.perNet[net]||0)+1; }
    else res.errors.push("mod fail " + des + "." + pn);
  }
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer("w16", 3000, r));
res.nets = await eda.pcb_Net.getAllNetsName();
return res;