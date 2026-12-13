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

// clear existing components and board-outline polylines; a swallowed clear
// failure would leave stale parts behind, so record it instead.
const existing = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
if (existing && existing.length) {
  try {
    const cleared = await eda.pcb_PrimitiveComponent.delete(existing);
    if (cleared === false) res.errors.push('clear components failed');
  } catch (e) { res.errors.push('clear components: ' + String(e).slice(0, 120)); }
}
const prims = await eda.pcb_Document.getPrimitivesInRegion(-1000000, 1000000, 1000000, -1000000, false);
const outlineIds = [];
for (const p of (prims || [])) {
  let layer = null, id = null;
  try { layer = p.getState_Layer(); id = p.getState_PrimitiveId(); } catch (e) {}
  if (layer === __OUTLINE_LAYER__ && id) outlineIds.push(id);
}
if (outlineIds.length) {
  try {
    const cleared = await eda.pcb_PrimitivePolyline.delete(outlineIds);
    if (cleared === false) res.errors.push('clear outline failed');
  } catch (e) { res.errors.push('clear outline: ' + String(e).slice(0, 120)); }
}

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
      { libraryUuid: p.libraryUuid, uuid: p.deviceUuid }, p.layer, p.x, p.y, p.rotation, false);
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
      // Geometry is parsed Python-side from the raw getState_Pad() value so
      // unknown shapes fail closed instead of defaulting to 40x40 mil.
      const shape = pad.getState_Pad ? pad.getState_Pad() : null;
      res.pads.push({ ref: p.ref, pin: num, x: Number(pad.getState_X()),
                      y: Number(pad.getState_Y()), shape, net,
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
// Stale leftovers from a failed clear must fail the write, not hide behind the
// per-part counter.
const finalIds = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
res.total_components = (finalIds || []).length;
const saved = await eda.pcb_Document.save();
if (saved === false) res.errors.push('save returned false');
await new Promise(r => eda.sys_Timer.setTimeoutTimer('p1', 2000, r));
res.nets = await eda.pcb_Net.getAllNetsName();
return res;
"""


_PAD_AXIS_SHAPES = frozenset({"RECT", "ELLIPSE", "OVAL"})


def _as_number(value):
    """Numeric view of a shape field, or None when it is not a number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _flatten_numbers(value, out: list[float]) -> None:
    if isinstance(value, (list, tuple)):
        for item in value:
            _flatten_numbers(item, out)
        return
    number = _as_number(value)
    if number is not None:
        out.append(number)


def pad_geometry(shape) -> tuple[float, float] | None:
    """Return ``(w, h)`` in mil for a raw ``getState_Pad()`` value.

    ``RECT``/``ELLIPSE``/``OVAL`` carry their size directly. ``NGON`` is
    ``["NGON", diameter, numberOfSides]``, so its bbox is the diameter
    square ``(d, d)``, not ``(diameter, sides)``. ``POLYGON`` points are
    flattened (flat ``[x1,y1,...]`` arrays, nested pairs, or segment lists
    with non-numeric commands such as ``"L"``) and their bounding box is
    the pad size. Returns ``None`` for anything unrecognised or degenerate
    so callers can fail closed.
    """
    if not isinstance(shape, (list, tuple)) or not shape:
        return None
    kind = shape[0]
    if not isinstance(kind, str):
        return None
    if kind in _PAD_AXIS_SHAPES:
        if len(shape) < 3:
            return None
        w = _as_number(shape[1])
        h = _as_number(shape[2])
        if w is None or h is None or w <= 0 or h <= 0:
            return None
        return (w, h)
    if kind == "NGON":
        if len(shape) < 3:
            return None
        diameter = _as_number(shape[1])
        sides = _as_number(shape[2])
        if diameter is None or sides is None or diameter <= 0 or sides <= 2:
            return None
        return (diameter, diameter)
    if kind == "POLYGON":
        coords: list[float] = []
        _flatten_numbers(shape[1:], coords)
        if len(coords) < 4 or len(coords) % 2:
            return None
        xs = coords[0::2]
        ys = coords[1::2]
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        if w <= 0 or h <= 0:
            return None
        return (w, h)
    return None


def pad_shape_type(shape) -> str:
    """Name of a raw pad shape for diagnostics (``pad shape <type>``)."""
    if isinstance(shape, (list, tuple)) and shape and isinstance(shape[0], str):
        return shape[0]
    return type(shape).__name__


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
        diameter = outline.get("diameter_mm")
        if diameter is None:
            raise DesignError("圆形板框缺少 diameter_mm")
        o = {"shape": "circle", "radius_mil": mm_to_mil(diameter / 2)}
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
                      "layer": p.layer,
                      "libraryUuid": lib, "deviceUuid": dev})
    job = {"outline": o, "parts": parts, "pinMap": pin_map}
    return (TEMPLATE
            .replace("__JOB__", json.dumps(job, ensure_ascii=False))
            .replace("__OUTLINE_LAYER__", str(BOARD_OUTLINE_LAYER)))
