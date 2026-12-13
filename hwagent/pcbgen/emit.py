"""Canvas-API payload: outline, components, pad nets; returns pad geometry."""
from __future__ import annotations

import json

from ..eda.base import mm_to_mil
from ..errors import DesignError

# Board outline is the dedicated outline layer in this editor.
BOARD_OUTLINE_LAYER = 11

TEMPLATE = r"""
const JOB = __JOB__;
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs || !pcbs.length) throw new Error('工程内没有 PCB 文档');
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('p0', 1200, r));
const res = { components: 0, pads: [], errors: [], nets: [] };

// clear existing components and board-outline polylines
const existing = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
if (existing && existing.length) await eda.pcb_PrimitiveComponent.delete(existing).catch(() => {});
const prims = await eda.pcb_Document.getPrimitivesInRegion(-1000000, 1000000, 1000000, -1000000, false);
const outlineIds = [];
for (const p of (prims || [])) {
  let layer = null, id = null;
  try { layer = p.getState_Layer(); id = p.getState_PrimitiveId(); } catch (e) {}
  if (layer === __OUTLINE_LAYER__ && id) outlineIds.push(id);
}
if (outlineIds.length) await eda.pcb_PrimitivePolyline.delete(outlineIds).catch(() => {});

const o = JOB.outline;
let poly;
if (o.shape === 'circle') {
  poly = eda.pcb_MathPolygon.createPolygon(['CIRCLE', 0, 0, o.radius_mil]);
} else {
  poly = eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, -o.height_mil / 2,
                                            o.width_mil, o.height_mil, 0, 0]);
}
await eda.pcb_PrimitivePolyline.create('', __OUTLINE_LAYER__, poly, 10, false);
for (const p of JOB.parts) {
  try {
    const comp = await eda.pcb_PrimitiveComponent.create(
      { libraryUuid: p.libraryUuid, uuid: p.deviceUuid }, 1, p.x, p.y, p.rotation, false);
    if (!comp) { res.errors.push('create ' + p.ref); continue; }
    if (comp.setState_Designator) comp.setState_Designator(p.ref);
    if (comp.done) await comp.done();
    const cid = comp.getState_PrimitiveId();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(cid);
    const expected = JOB.pinMap[p.ref] || {};
    const assigned = new Set();
    for (const pin of (pins || [])) {
      const num = String(pin.getState_PadNumber());
      const net = expected[num] || '';
      if (!net) continue;
      const padId = pin.getState_PrimitiveId();
      await eda.pcb_PrimitivePad.modify(padId, { net });
      const pad = await eda.pcb_PrimitivePad.get(padId);
      if (!pad) { res.errors.push('pad ' + p.ref + '.' + num); continue; }
      const got = String(pad.getState_Net() || '');
      if (got !== net) {
        res.errors.push('net ' + p.ref + '.' + num + ' ' + net + '->' + got);
        continue;
      }
      assigned.add(num);
      let w = 40, h = 40;
      let shape = pad.getState_Pad ? pad.getState_Pad() : null;
      if (Array.isArray(shape)) {
        if (shape[0] === 'RECT') { w = Number(shape[1]) || 40; h = Number(shape[2]) || 40; }
        else if (shape[0] === 'ELLIPSE') { w = Number(shape[1]) || 40; h = Number(shape[2]) || 40; }
      }
      res.pads.push({ ref: p.ref, pin: num, x: Number(pad.getState_X()),
                      y: Number(pad.getState_Y()), w, h, net,
                      layer: Number(pad.getState_Layer()) || 1 });
    }
    // Every pin the board model ties to a net must exist on the footprint and
    // carry that net; otherwise fail closed instead of shipping a partial PCB.
    for (const num of Object.keys(expected)) {
      if (!assigned.has(String(num))) res.errors.push('noPin ' + p.ref + '.' + num);
    }
    res.components++;
  } catch (e) { res.errors.push(p.ref + ': ' + String(e).slice(0, 120)); }
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('p1', 2000, r));
res.nets = await eda.pcb_Net.getAllNetsName();
return res;
"""


def _runtime_ids(part, ref: str) -> tuple[str, str]:
    """Accept a RuntimePart dataclass or a plain mapping."""
    lib = getattr(part, "library_uuid", None)
    dev = getattr(part, "device_uuid", None)
    if lib is None and isinstance(part, dict):
        lib = part.get("library_uuid")
    if dev is None and isinstance(part, dict):
        dev = part.get("device_uuid")
    if not lib or not dev:
        raise DesignError(f"{ref}: 运行时器件缺少 library_uuid/device_uuid")
    return str(lib), str(dev)


def emit_place_js(board_doc: dict, placements: dict, runtime_parts: dict) -> str:
    outline = board_doc["board"]["outline"]
    if outline.get("shape") == "circle":
        o = {"shape": "circle",
             "radius_mil": mm_to_mil(outline.get("diameter_mm", 45) / 2)}
    else:
        o = {"shape": "rect",
             "width_mil": mm_to_mil(outline["width_mm"]),
             "height_mil": mm_to_mil(outline["height_mm"])}

    instances = board_doc["instances"]
    missing = sorted(set(instances) - set(placements))
    extra = sorted(set(placements) - set(instances))
    if missing or extra:
        parts = []
        if missing:
            parts.append("未放置 " + ", ".join(missing))
        if extra:
            parts.append("未知器件 " + ", ".join(extra))
        raise DesignError("PCB 放置不完整: " + "; ".join(parts))

    pin_map = {}
    for net, members in (board_doc.get("nets") or {}).items():
        for m in members:
            ref, pin = m.split(".", 1)
            pin_map.setdefault(ref, {})[pin] = net
    parts = []
    for ref, p in placements.items():
        inst = instances[ref]
        rp = runtime_parts.get(inst["lcsc"])
        if rp is None:
            raise DesignError(f"{ref}: 缺少运行时器件 {inst['lcsc']}")
        lib, dev = _runtime_ids(rp, ref)
        parts.append({"ref": ref, "x": p.x, "y": p.y, "rotation": p.rotation,
                      "libraryUuid": lib, "deviceUuid": dev})
    job = {"outline": o, "parts": parts, "pinMap": pin_map}
    return (TEMPLATE
            .replace("__JOB__", json.dumps(job, ensure_ascii=False))
            .replace("__OUTLINE_LAYER__", str(BOARD_OUTLINE_LAYER)))
