"""Canvas-API payload: outline, components, pad nets; returns pad geometry."""
from __future__ import annotations

import json

from ..eda.base import mm_to_mil
from ..errors import DesignError

# Board outline is the dedicated outline layer in this editor.
BOARD_OUTLINE_LAYER = 11

# Router power nets (see ``router._width``); they get the wide trace class.
POWER_NETS = ("+5V", "VBUS", "VCC", "SYS", "BATT")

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
  // An 'R' polygon grows toward -y from its anchor. Anchor the top edge at
  // +height/2 so the outline is centred on the origin, where the placer puts
  // the parts; anchoring at -height/2 puts the board entirely below them.
  poly = eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, o.height_mil / 2,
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


# GND is never traced. A via-in-pad on every GND SMD pad ties the top and
# bottom GND pours together where a pour island would otherwise leave a
# ratline; the pour itself does all the connecting.
GND_PAD_VIAS = r"""
const seenVia = new Set();
for (const v of ((await eda.pcb_PrimitiveVia.getAll()) || [])) {
  seenVia.add(v.getState_Net() + ':' + Math.round(v.getState_X() * 100) + ':' +
              Math.round(v.getState_Y() * 100));
}
for (const p of ((await eda.pcb_PrimitivePad.getAll()) || [])) {
  if (String(p.getState_Net() || '') !== 'GND') continue;
  if (Number(p.getState_Layer()) !== 1) continue;
  const gx = Number(p.getState_X()), gy = Number(p.getState_Y());
  const key = 'GND:' + Math.round(gx * 100) + ':' + Math.round(gy * 100);
  if (seenVia.has(key)) continue;
  await eda.pcb_PrimitiveVia.create('GND', gx, gy, 12, 24, 0, null, null, false);
  seenVia.add(key);
}
"""

ROUTES_TEMPLATE = r"""
const JOB = __JOB__;
const res = { tracks: 0, vias: 0, errors: [], rats: [] };
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('rt0', 1000, r));
for (const t of JOB.tracks) {
  const l = await eda.pcb_PrimitiveLine.create(
    t.net, t.layer, t.x1, t.y1, t.x2, t.y2, t.width, false);
  l ? res.tracks++ : res.errors.push('line ' + t.net);
}
for (const v of JOB.vias) {
  const x = await eda.pcb_PrimitiveVia.create(v.net, v.x, v.y, v.hole,
                                              v.diameter, 0, null, null, false);
  x ? res.vias++ : res.errors.push('via ' + v.net);
}
__GND_VIAS__
if (JOB.pour) {
  const o = JOB.outline;
  const poly = o.shape === 'circle'
    ? eda.pcb_MathPolygon.createPolygon(['CIRCLE', 0, 0, o.radius_mil])
    : eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, o.height_mil / 2,
                                        o.width_mil, o.height_mil, 0, 0]);
  await eda.pcb_PrimitivePour.create('GND', 1, poly, 'solid', false,
                                     'GND-Top', 0, 10, false);
  await eda.pcb_PrimitivePour.create('GND', 2, poly, 'solid', false,
                                     'GND-Bottom', 0, 10, false);
  await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('rt1', 4000, r));
// getRatlines is paginated (default 200); read every page so no ratline is
// hidden on a larger board.
const allRats = [];
let ratCursor = null, moreRats = true;
for (let i = 0; i < 50 && moreRats; i++) {
  const page = await eda.pcb_Document.getRatlines(
    ratCursor ? { limit: 200, cursor: ratCursor } : { limit: 200 });
  allRats.push(...((page && page.items) || []));
  moreRats = !!(page && page.hasMore && page.nextCursor);
  ratCursor = (page && page.nextCursor) || null;
}
res.rats = allRats.map(r => r.net);
return res;
"""

# ``startAutoRouting`` is an asynchronous job: geometry is only committed when
# the job reaches ``completed``. The fixed sleep in the plan is not enough, so
# poll ``getAutoJobStatus`` and cancel a job that never finishes before pouring.
# GND is excluded because it is poured, not routed.
AUTOROUTE_TEMPLATE = r"""
const JOB = __JOB__;
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
await new Promise(r => eda.sys_Timer.setTimeoutTimer('ar0', 1000, r));
const OPT = (typeof EPCB_AutoRoutingOptimization !== 'undefined')
  ? EPCB_AutoRoutingOptimization.ULTRA_FAST : 2;
const REMOVE = (typeof EPCB_AutoRoutingExistingPrimitiveMode !== 'undefined')
  ? EPCB_AutoRoutingExistingPrimitiveMode.REMOVE : 'remove';
const job = await eda.pcb_Document.startAutoRouting({
  optimization: OPT,
  existingPrimitiveMode: REMOVE,
  engineConfig: {
    // Prefer top-layer signal routing so the bottom pour stays continuous.
    layers: JOB.layers,
    classes: JOB.classes,
    // GND is poured, never traced.
    skipNets: ['GND'],
    pours: JOB.pours
  }
});
let state = 'unknown', jobError = null;
for (let i = 0; i < 180; i++) {
  const st = await eda.pcb_Document.getAutoJobStatus(job.jobId);
  if (!st) { state = 'missing'; break; }
  state = st.state;
  if (state === 'completed' || state === 'failed' || state === 'canceled') {
    jobError = st.error || null;
    break;
  }
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('ar' + i, 1000, r));
}
if (state !== 'completed' && state !== 'failed' && state !== 'canceled') {
  try { await eda.pcb_Document.cancelAutoJob(job.jobId); } catch (e) {}
  state = 'timeout';
}
__GND_VIAS__
const o = JOB.outline;
const poly = o.shape === 'circle'
  ? eda.pcb_MathPolygon.createPolygon(['CIRCLE', 0, 0, o.radius_mil])
  : eda.pcb_MathPolygon.createPolygon(['R', -o.width_mil / 2, o.height_mil / 2,
                                      o.width_mil, o.height_mil, 0, 0]);
// The job may already have written the declared pours; never duplicate them.
const existing = await eda.pcb_PrimitivePour.getAll();
const have = new Set((existing || []).map(p => p.getState_Layer() + ':' + p.getState_Net()));
if (!have.has('1:GND')) {
  await eda.pcb_PrimitivePour.create('GND', 1, poly, 'solid', false,
                                     'GND-Top', 0, 10, false);
}
if (!have.has('2:GND')) {
  await eda.pcb_PrimitivePour.create('GND', 2, poly, 'solid', false,
                                     'GND-Bottom', 0, 10, false);
}
await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('arw', 4000, r));
const allRats = [];
let ratCursor = null, moreRats = true;
for (let i = 0; i < 50 && moreRats; i++) {
  const page = await eda.pcb_Document.getRatlines(
    ratCursor ? { limit: 200, cursor: ratCursor } : { limit: 200 });
  allRats.push(...((page && page.items) || []));
  moreRats = !!(page && page.hasMore && page.nextCursor);
  ratCursor = (page && page.nextCursor) || null;
}
return { jobId: job && job.jobId, state, error: jobError,
         rats: allRats.map(r => r.net) };
"""


def _outline_job(board_doc: dict) -> dict:
    o = board_doc["board"]["outline"]
    if o.get("shape") == "circle":
        diameter = o.get("diameter_mm")
        if (isinstance(diameter, bool)
                or not isinstance(diameter, (int, float))
                or diameter <= 0):
            raise DesignError("圆形板框 diameter_mm 缺失或非正")
        return {"shape": "circle", "radius_mil": mm_to_mil(diameter / 2)}
    return {"shape": "rect", "width_mil": mm_to_mil(o["width_mm"]),
            "height_mil": mm_to_mil(o["height_mm"])}


def emit_routes_js(route_result, board_doc: dict, pour: bool = True) -> str:
    job = {"outline": _outline_job(board_doc), "pour": pour,
           "tracks": [t.__dict__ for t in route_result.tracks],
           "vias": [v.__dict__ for v in route_result.vias]}
    js = ROUTES_TEMPLATE.replace("__JOB__",
                                 json.dumps(job, ensure_ascii=False))
    return js.replace("__GND_VIAS__", GND_PAD_VIAS if pour else "")


def emit_editor_autoroute_js(board_doc: dict) -> str:
    # Mirror the router's power-net set so the same nets get the 32 mil class.
    nets = list((board_doc.get("nets") or {}).keys())
    power_nets = [n for n in POWER_NETS if n in nets]
    power = {"name": "PWR", "width": 32, "priority": 20, "nets": power_nets}
    signals = [n for n in nets if n not in POWER_NETS and n != "GND"]
    classes = [power, {"name": "SIG", "width": 10, "priority": 10,
                       "nets": signals}]
    job = {"classes": classes, "outline": _outline_job(board_doc),
           "layers": [{"id": 1, "dir": "V"}],
           "pours": [{"layer": 1, "net": "GND"},
                     {"layer": 2, "net": "GND"}]}
    js = AUTOROUTE_TEMPLATE.replace("__JOB__",
                                    json.dumps(job, ensure_ascii=False))
    return js.replace("__GND_VIAS__", GND_PAD_VIAS)
