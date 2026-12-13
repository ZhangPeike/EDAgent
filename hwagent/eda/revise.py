"""Patch an existing ``.eprj3`` for additive revision + changed pin nets.

``design_map.json`` records the primitive id of every stub and its terminating
net label/flag.  The revision removes only the primitives of *changed* pins
(here ``U1.4`` ``+5V`` -> ``RESET``) and adds the new parts/pins, so the rest of
the existing schematic is untouched.  New PCB components are placed in free
space beside the existing deterministic placements.

Routing is *not* incremental-only: the editor autorouter runs with
``existingPrimitiveMode: REMOVE``, so it rips up all existing copper and
re-routes the whole board.  The board outline, component placements and
pad-net assignments are preserved; the whole-board fallback is recorded as
``used_editor_fallback``.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..fsutil import atomic_write_text
from ..pcbgen.emit import (emit_editor_autoroute_js, pad_geometry,
                           pad_shape_type)
from ..pcbgen.placer import EDGE_MARGIN, Placement, place
from ..pcbgen.sizes import package_size_mil
from .base import EdaError, mm_to_mil

# Match ``schgen.layout`` (X0/DX/DY) so new symbols sit on the same grid rows.
SYM_X0, SYM_DX, SYM_Y0, SYM_DY = 140, 250, 650, 180
SYM_COLS = 4
SYM_ROWS = 4
# 4 columns x 4 rows on the A4 sheet; a 17th symbol would leave the sheet.
SYM_SLOTS = SYM_COLS * SYM_ROWS
# A4 landscape source coordinates (origin top-left, y grows downward).
A4_W, A4_H = 1170, 825
# Conservative half-extent so a symbol body never pokes past the sheet edge.
SYM_MARGIN = 80

PATCH_JS = r"""
const JOB = __JOB__;
const projectId = (await eda.dmt_Project.getCurrentProjectInfo()).uuid;
const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
if (!schs || !schs.length) throw new Error('工程内没有原理图');
let sch = schs[0];
let pages = (sch.page || []);
let basePage = pages[0] || {};
let addedPage = null;
const res = { removed: 0, added: 0, errors: [], map: [],
              basePage: basePage.name || null, addedPage: null };

// Added parts live on a second page so they stay inside the A4 sheet. Creating
// a page updates the project tree asynchronously, so re-read it after the
// create/rename and only then build the page identities.
if ((JOB.add || []).length) {
  addedPage = pages.find(p => p && String(p.name || '').toLowerCase() === 'p2')
              || (pages.length > 1 ? pages[1] : null);
  if (!addedPage) {
    const pageUuid = await eda.dmt_Schematic.createSchematicPage(sch.uuid);
    if (!pageUuid) throw new Error('createSchematicPage 失败');
    await eda.dmt_Project.waitForReady(projectId).catch(() => false);
    const reread = await eda.dmt_Schematic.getAllSchematicsInfo();
    if (!reread || !reread.length || !((reread[0].page || []).length)) {
      throw new Error('新增图页后重新读取原理图/图页为空');
    }
    sch = reread[0];
    pages = sch.page || [];
    // Never fall back to an arbitrary page: renaming the base page to P2 would
    // silently move the added symbols onto P1 and hide a failed page create.
    addedPage = pages.find(p => p && p.uuid === pageUuid) || null;
    if (!addedPage) {
      throw new Error('新增图页后无法定位新图页（uuid=' + pageUuid + '）');
    }
  }
  if (!addedPage || !addedPage.uuid) {
    throw new Error('无法定位新增原理图页 P2');
  }
  // Stable name for design_map; the editor may normalise it, so re-read.
  if (String(addedPage.name || '').toLowerCase() !== 'p2') {
    await eda.dmt_Schematic.modifySchematicPageName(addedPage.uuid, 'P2')
      .catch(() => false);
    await eda.dmt_Project.waitForReady(projectId).catch(() => false);
  }
  const info = await eda.dmt_Schematic.getSchematicPageInfo(addedPage.uuid)
    .catch(() => null);
  if (info && info.name) addedPage.name = info.name;
  res.addedPage = addedPage.name || null;
}
basePage = pages.find(p => p && (!addedPage || p.uuid !== addedPage.uuid))
           || basePage || pages[0] || {};
const baseIdentity = { projectId, schematicName: sch.name,
                       pageName: basePage.name };
const addedIdentity = addedPage
  ? { projectId, schematicName: sch.name, pageName: addedPage.name } : null;

// 1) remove only the changed pins' label/flag, then the wire. Deleting a
// wire can cascade-delete its attached label, so remove the label first.
// PRIMITIVE_NOT_FOUND means the target is already absent (the desired end
// state), not a design failure; an actually stale label would still surface
// as an ERC duplicate-net error.
const benign = code => code === 'PRIMITIVE_NOT_FOUND';
for (const e of (JOB.remove || [])) {
  try {
    if (e.labelId) {
      const r = await eda.sch_SourcePrimitiveAttribute.removeNetLabel(
        { ...baseIdentity, primitiveId: e.labelId, net: e.net });
      if (r && r.ok === false && !benign(r.error && r.error.code)) {
        res.errors.push('remove label ' + e.ref + '.' + e.pin + ': '
                        + (r.error && r.error.code));
      }
    }
    if (e.flagId) {
      const r = await eda.sch_SourcePrimitiveComponent.removeNetFlag(
        { ...baseIdentity, primitiveId: e.flagId });
      if (r && r.ok === false && !benign(r.error && r.error.code)) {
        res.errors.push('remove flag ' + e.ref + '.' + e.pin + ': '
                        + (r.error && r.error.code));
      }
    }
    if (e.wireId) {
      const r = await eda.sch_SourcePrimitiveWire.remove(
        { ...baseIdentity, primitiveId: e.wireId });
      if (r && r.ok === false && !benign(r.error && r.error.code)) {
        res.errors.push('remove wire ' + e.ref + '.' + e.pin + ': '
                        + (r.error && r.error.code));
      }
    }
    res.removed++;
  } catch (err) {
    res.errors.push('remove ' + e.ref + '.' + e.pin + ': '
                    + String(err).slice(0, 100));
  }
}

// 2) add the new component symbols before querying any pin geometry.
const primIds = {};
for (const p of (JOB.add || [])) {
  if (!addedIdentity) { res.errors.push('add ' + p.ref + ': 无新增图页'); continue; }
  const r = await eda.sch_SourcePrimitiveComponent.add({
    ...addedIdentity, libraryUuid: p.libraryUuid, name: p.symbolName,
    x: p.x, y: p.y, designator: p.ref, rotation: 0 });
  if (r && r.ok) {
    primIds[p.ref] = r.value.primitiveId;
    res.added++;
  } else {
    res.errors.push('add ' + p.ref + ': '
                    + (r && r.error ? r.error.code : 'failed'));
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});

const GRID = 10;
const snapNear = v => Math.round(v / GRID) * GRID;
const snapOut = (v, d) => d > 0 ? Math.ceil(v / GRID) * GRID
                               : Math.floor(v / GRID) * GRID;
const sideSeq = {};
const dirOf = { left: [-1, 0], right: [1, 0], top: [0, 1], bottom: [0, -1] };

// Mirror schgen/emit.py: snap the label/flag anchor onto the 10-unit grid and
// jog the stub when the pin itself is 5 units off it.
async function addStub(identity, pageName, ref, componentId, pin, net, anchor) {
  const g = await eda.sch_SourcePin.getGeometry(
    { ...identity, primitiveId: componentId });
  if (!g || !g.ok) { res.errors.push('pinGeo ' + ref + '.' + pin); return null; }
  const pg = (g.value || []).find(x => String(x.pinNumber) === String(pin));
  if (!pg) { res.errors.push('noPin ' + ref + '.' + pin); return null; }
  const [dx, dy] = dirOf[pg.side] || [1, 0];
  const sk = ref + ':' + pg.side;
  let len = 20;
  if (['left', 'right', 'top', 'bottom'].includes(pg.side)) {
    sideSeq[sk] = (sideSeq[sk] || 0) + 1;
    len = 20 + 10 * ((sideSeq[sk] - 1) % 4);
  }
  let ex, ey, line;
  if (dx !== 0) {
    ex = snapOut(pg.x + dx * len, dx);
    ey = snapNear(pg.y);
    line = ey === pg.y ? [[pg.x, pg.y], [ex, ey]]
                       : [[pg.x, pg.y], [ex, pg.y], [ex, ey]];
  } else {
    ey = snapOut(pg.y + dy * len, dy);
    ex = snapNear(pg.x);
    line = ex === pg.x ? [[pg.x, pg.y], [ex, ey]]
                       : [[pg.x, pg.y], [pg.x, ey], [ex, ey]];
  }
  const w = await eda.sch_SourcePrimitiveWire.add(
    { ...identity, line, net });
  if (!w || !w.ok) {
    res.errors.push('wire ' + ref + '.' + pin + ': '
                    + (w && w.error ? w.error.code : 'failed'));
    return null;
  }
  // Record x/y for auditing: the added symbol anchor when known (new parts),
  // otherwise the terminating label/flag anchor as a fallback.
  const entry = { ref, pin, net, componentId, page: pageName,
                  wireId: (w.value || {}).primitiveId,
                  x: anchor ? anchor[0] : ex, y: anchor ? anchor[1] : ey };
  let termOk = false;
  if (net === 'GND' && dy === -1) {
    const f = await eda.sch_SourcePrimitiveComponent.addNetFlag(
      { ...identity, type: 'Ground', net, x: ex, y: ey });
    if (f && f.ok) { entry.flagId = (f.value || {}).primitiveId; termOk = true; }
    else res.errors.push('flag ' + ref + '.' + pin + ': '
                         + (f && f.error ? f.error.code : 'failed'));
  } else if (net === '+5V' && dy === 1) {
    const f = await eda.sch_SourcePrimitiveComponent.addNetFlag(
      { ...identity, type: 'Power', net, x: ex, y: ey });
    if (f && f.ok) { entry.flagId = (f.value || {}).primitiveId; termOk = true; }
    else res.errors.push('flag ' + ref + '.' + pin + ': '
                         + (f && f.error ? f.error.code : 'failed'));
  } else {
    const l = await eda.sch_SourcePrimitiveAttribute.addNetLabel(
      { ...identity, net, x: ex, y: ey });
    if (l && l.ok) { entry.labelId = (l.value || {}).primitiveId; termOk = true; }
    else res.errors.push('label ' + ref + '.' + pin + ': '
                         + (l && l.error ? l.error.code : 'failed'));
  }
  if (termOk) res.map.push(entry);
  return entry;
}

// 3) changed pins on existing symbols stay on the base page.
for (const c of (JOB.changed || [])) {
  await addStub(baseIdentity, basePage.name, c.ref, c.componentId, c.pin, c.net);
}
// 4) pins of the new symbols live on the added page.
for (const p of (JOB.add || [])) {
  if (!primIds[p.ref] || !addedIdentity) continue;
  for (const [pin, net] of Object.entries(p.pins || {})) {
    await addStub(addedIdentity, addedPage.name, p.ref, primIds[p.ref], pin,
                  net, [p.x, p.y]);
  }
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId }).catch(() => {});
// Open the added page first, then the base page, so both canvases rebuild
// before the project-wide consistency wait.
for (const pg of [addedPage, basePage]) {
  if (!pg || !pg.uuid) continue;
  const tabId = await eda.dmt_EditorControl.openDocument(pg.uuid)
    .catch(() => undefined);
  if (tabId) {
    await eda.dmt_EditorControl.waitForDocumentReady(tabId, 60000)
      .catch(() => false);
  }
}
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 })
  .catch(() => {});
return res;
"""

PCB_ADD_JS = r"""
const JOB = __JOB__;
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs || !pcbs.length) throw new Error('工程内没有 PCB 文档');
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
const res = { added: 0, changed: 0, pads: [], errors: [] };
for (const p of JOB.parts) {
  try {
    const c = await eda.pcb_PrimitiveComponent.create(
      { libraryUuid: p.libraryUuid, uuid: p.deviceUuid },
      1, p.x, p.y, 0, false);
    if (!c) { res.errors.push('create ' + p.ref); continue; }
    if (c.setState_Designator) c.setState_Designator(p.ref);
    if (c.done) await c.done();
    const cid = c.getState_PrimitiveId();
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(cid);
    const expected = p.pins || {};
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
      res.pads.push({
        ref: p.ref, pin: num,
        x: Number(pad.getState_X()), y: Number(pad.getState_Y()),
        shape: pad.getState_Pad ? pad.getState_Pad() : null,
        net, layer: Number(pad.getState_Layer()) || 1 });
    }
    // Every netted pin of a new part must land on its pad.
    for (const num of Object.keys(expected)) {
      if (!assigned.has(String(num))) res.errors.push('noPin ' + p.ref + '.' + num);
    }
    res.added++;
  } catch (e) {
    res.errors.push(p.ref + ': ' + String(e).slice(0, 120));
  }
}
// Existing pins whose net changed (U1.4: +5V -> RESET) must move on the PCB
// too, otherwise pad-net comparison and the router keep the old net.
const changeByRef = {};
for (const c of (JOB.changes || [])) {
  (changeByRef[c.ref] = changeByRef[c.ref] || []).push(c);
}
if (Object.keys(changeByRef).length) {
  const located = {};
  const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
  for (const id of (ids || [])) {
    const comp = await eda.pcb_PrimitiveComponent.get(id);
    const ref = comp && comp.getState_Designator ? comp.getState_Designator() : '';
    if (!changeByRef[ref]) continue;
    located[ref] = located[ref] || new Set();
    const want = {};
    for (const c of changeByRef[ref]) want[String(c.pin)] = c.net;
    const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    for (const p of (pins || [])) {
      const num = String(p.getState_PadNumber());
      const net = want[num];
      if (net === undefined) continue;
      located[ref].add(num);
      const padId = p.getState_PrimitiveId();
      await eda.pcb_PrimitivePad.modify(padId, { net });
      const pad = await eda.pcb_PrimitivePad.get(padId);
      if (!pad || String(pad.getState_Net() || '') !== net) {
        res.errors.push('change ' + ref + '.' + num + ' -> ' + net);
      } else {
        res.changed++;
      }
    }
  }
  // A changed ref/pad that cannot be located leaves stale copper behind; the
  // pad-net compare catches it too, but report it here explicitly.
  for (const [ref, changes] of Object.entries(changeByRef)) {
    for (const c of changes) {
      const pin = String(c.pin);
      if (!located[ref] || !located[ref].has(pin)) {
        res.errors.push('missing ' + ref + '.' + pin);
      }
    }
  }
}
const saved = await eda.pcb_Document.save();
if (saved === false) res.errors.push('save returned false');
await new Promise(r => eda.sys_Timer.setTimeoutTimer('pa1', 1500, r));
return res;
"""

ALL_PADS_JS = r"""
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pcb = pcbs[0];
const tab = await eda.dmt_EditorControl.openDocument(pcb.uuid);
if (tab) { await eda.dmt_EditorControl.waitForDocumentReady(tab, 60000);
           await eda.dmt_EditorControl.activateDocument(tab); }
const res = { pads: [], errors: [] };
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
for (const id of (ids || [])) {
  const c = await eda.pcb_PrimitiveComponent.get(id);
  const ref = c && c.getState_Designator ? c.getState_Designator() : '';
  const pins = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  for (const p of (pins || [])) {
    const pad = await eda.pcb_PrimitivePad.get(p.getState_PrimitiveId());
    if (!pad) continue;
    res.pads.push({ ref, pin: String(p.getState_PadNumber()),
                    x: Number(pad.getState_X()),
                    y: Number(pad.getState_Y()),
                    net: pad.getState_Net(),
                    shape: pad.getState_Pad ? pad.getState_Pad() : null });
  }
}
return res;
"""


def _pins_of(board: dict, ref: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for net, members in (board.get("nets") or {}).items():
        for member in members:
            r, sep, pin = str(member).partition(".")
            if sep and pin and r == ref:
                out[pin] = net
    return out


def _box(p: Placement, w: float, h: float):
    return (p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2)


def _overlap(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _place_added_pcb(board_before: dict, board_after: dict,
                     catalog) -> dict[str, Placement]:
    """Place only the new refs, avoiding the existing board's real positions.

    ``place(board_before)`` reproduces the deterministic layout used when the
    project was created, so its boxes describe the components already on the
    PCB.  New anchored parts (switch/connector) keep their edge slot; the rest
    shelf-pack into free cells without moving anything that already exists.
    """
    before_instances = board_before.get("instances") or {}
    after_instances = board_after.get("instances") or {}
    base = place(board_before, catalog) if before_instances else {}
    sizes = {r: package_size_mil(i.get("package"))
             for r, i in after_instances.items()}
    occupied = [_box(p, *sizes[r]) for r, p in base.items() if r in sizes]

    outline = board_after["board"]["outline"]
    if outline.get("shape") == "circle":
        raise EdaError("增量改版暂只支持矩形板框")
    w = mm_to_mil(outline["width_mm"])
    h = mm_to_mil(outline["height_mm"])
    x0, y0, x1, y1 = -w / 2, -h / 2, w / 2, h / 2
    margin, edge = 60.0, EDGE_MARGIN
    inner = (x0 + margin, y0 + margin, x1 - margin, y1 - margin)

    added = sorted(set(after_instances) - set(before_instances))
    out: dict[str, Placement] = {}

    def _anchored(ref: str, cand: Placement, cw: float, ch: float) -> bool:
        box = _box(cand, cw, ch)
        # Same 20 mil edge clearance as the base placer.
        fits = (box[0] >= x0 + EDGE_MARGIN and box[2] <= x1 - EDGE_MARGIN
                and box[1] >= y0 + EDGE_MARGIN
                and box[3] <= y1 - EDGE_MARGIN
                and not any(_overlap(box, o) for o in occupied))
        if fits:
            out[ref] = cand
            occupied.append(box)
        return fits

    for ref in added:
        inst = after_instances[ref]
        kind = inst.get("kind")
        cw, ch = sizes[ref]
        if kind == "switch":
            _anchored(ref, Placement(ref, x1 - cw / 2 - edge,
                                     y0 + ch / 2 + 40, 0), cw, ch)
        elif kind == "connector":
            left = "USB" in str(inst.get("package") or "").upper()
            cx = (x0 + cw / 2 + edge) if left else (x1 - cw / 2 - edge)
            _anchored(ref, Placement(ref, cx, 0, 0), cw, ch)

    rest = [r for r in added if r not in out]
    rest.sort(key=lambda r: (-sizes[r][1], r))
    step = 20.0
    for ref in rest:
        cw, ch = sizes[ref]
        found = None
        y = inner[3] - ch / 2
        while y >= inner[1] + ch / 2 and found is None:
            x = inner[0] + cw / 2
            while x <= inner[2] - cw / 2:
                cand = Placement(ref, x, y, 0)
                box = _box(cand, cw, ch)
                if (box[0] >= inner[0] and box[2] <= inner[2]
                        and box[1] >= inner[1] and box[3] <= inner[3]
                        and not any(_overlap(box, o) for o in occupied)):
                    found = cand
                    break
                x += step
            y -= step
        if found is None:
            raise EdaError(f"{ref}: 板框内放不下 {cw}x{ch} mil 封装")
        out[ref] = found
        occupied.append(_box(found, cw, ch))
    return out


def _place_added_symbols(board_before: dict, board_after: dict,
                         runtime_parts, start_index: int = 0
                         ) -> dict[str, tuple[float, float]]:
    """Place new symbols on the fresh page using the base grid from the top.

    Added parts go on the second schematic page (``P2``), which is its own A4
    sheet. The first row starts at ``SYM_Y0`` and grows downward; every anchor
    must stay inside the A4 bounds with a conservative symbol-body margin so
    ERC cannot report ``OBJECTOUTSIDESHEET``.

    ``start_index`` seeds the global grid position with the symbols already on
    ``P2`` (from previous revisions), so a later revision continues after them
    instead of stacking on top of the first revision's parts.
    """
    before_instances = board_before.get("instances") or {}
    added = sorted(set(board_after.get("instances") or {}) - set(before_instances))
    out: dict[str, tuple[float, float]] = {}
    for i, ref in enumerate(added):
        index = start_index + i
        if index >= SYM_SLOTS:
            raise EdaError(
                f"{ref}: P2 图页已无空位放置新增符号（索引 {index} ≥ "
                f"{SYM_SLOTS}）")
        inst = board_after["instances"][ref]
        rp = runtime_parts[inst["lcsc"]]
        ax = float(_runtime_align(rp, "align_x"))
        ay = float(_runtime_align(rp, "align_y"))
        x = SYM_X0 + (index % SYM_COLS) * SYM_DX + ax
        y = SYM_Y0 - (index // SYM_COLS) * SYM_DY + ay
        if not (SYM_MARGIN <= x <= A4_W - SYM_MARGIN
                and SYM_MARGIN <= y <= A4_H - SYM_MARGIN):
            raise EdaError(
                f"{ref}: 新增符号超出 A4 图页 (x={x:.0f}, y={y:.0f})")
        out[ref] = (x, y)
    return out


def _p2_start_index(old_map: list[dict]) -> int:
    """Number of distinct symbols already placed on P2.

    ``design_map`` stores one entry per *stub* (ref+pin), so counting entries
    overcounts symbols and pushes the next revision's placement off the grid.
    Count unique refs on the added page instead.
    """
    return len({e.get("ref") for e in old_map
                if isinstance(e, dict) and e.get("page") == "P2"
                and e.get("ref") is not None})


def _runtime_align(rp, name: str) -> float:
    value = getattr(rp, name, None)
    if value is None and isinstance(rp, dict):
        value = rp.get(name)
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _runtime_field(rp, name: str) -> str:
    value = getattr(rp, name, None)
    if value is None and isinstance(rp, dict):
        value = rp.get(name)
    if not value:
        raise EdaError(f"运行时器件缺少 {name}")
    return str(value)


def patch_eda(adapter, project_root: Path, eda, board_before: dict,
              board_after: dict, runtime_parts: dict, catalog=None) -> dict:
    root = Path(project_root)
    before_instances = board_before.get("instances") or {}
    after_instances = board_after.get("instances") or {}
    added = sorted(set(after_instances) - set(before_instances))

    # Only existing refs can have changed pins; new refs are added wholesale.
    changed: list[tuple[str, str, str]] = []
    for ref in sorted(before_instances):
        before = _pins_of(board_before, ref)
        after = _pins_of(board_after, ref)
        for pin, net in after.items():
            if before.get(pin) != net:
                changed.append((ref, pin, net))

    # Nothing to revise: skip the editor entirely. In particular, do not rip up
    # and re-route the whole board for an empty delta.
    if not added and not changed:
        return {"schematic": {"removed": 0, "added": 0, "errors": [], "map": [],
                              "basePage": None, "addedPage": None},
                "pcb": {"added": 0, "changed": 0, "pads": [], "errors": []},
                "autoroute": None, "keepouts": [], "keepouts_created": 0,
                "rats": [], "used_editor_fallback": False}

    map_path = root / "design_map.json"
    old_map: list[dict] = []
    if map_path.exists():
        loaded = json.loads(map_path.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            old_map = loaded
    by_pin = {}
    for entry in old_map:
        if isinstance(entry, dict) and entry.get("ref") is not None \
                and entry.get("pin") is not None:
            by_pin[(str(entry["ref"]), str(entry["pin"]))] = entry

    remove = []
    changed_job = []
    for ref, pin, net in changed:
        entry = by_pin.get((ref, pin))
        if (entry is None or not entry.get("componentId")
                or not entry.get("wireId")
                or not (entry.get("labelId") or entry.get("flagId"))):
            raise EdaError(
                f"design_map.json 缺少 {ref}.{pin} 的图元映射，无法增量改版")
        remove.append(entry)
        changed_job.append({"ref": ref, "pin": pin, "net": net,
                            "componentId": entry["componentId"]})

    # A previous revision may already have placed symbols on P2. Continue the
    # deterministic grid after them instead of restarting at index 0 and
    # stacking new parts on top of the existing ones. Count symbols (unique
    # refs), not stub entries: a symbol has one entry per netted pin.
    sym_positions = _place_added_symbols(board_before, board_after,
                                         runtime_parts,
                                         start_index=_p2_start_index(old_map))
    add = []
    for ref in added:
        inst = after_instances[ref]
        rp = runtime_parts[inst["lcsc"]]
        x, y = sym_positions[ref]
        add.append({"ref": ref,
                    "libraryUuid": _runtime_field(rp, "library_uuid"),
                    "symbolName": _runtime_field(rp, "symbol_name"),
                    "x": x, "y": y,
                    "pins": _pins_of(board_after, ref)})

    job = {"remove": remove, "changed": changed_job, "add": add}
    out = adapter.invoke(eda.session,
                         PATCH_JS.replace("__JOB__",
                                          json.dumps(job, ensure_ascii=False)),
                         timeout_ms=240_000)
    if not isinstance(out, dict):
        raise EdaError("原理图增量补丁返回异常")
    if out.get("errors"):
        raise EdaError("增量原理图补丁失败: "
                       + "; ".join(str(e) for e in out["errors"][:5]))
    removed_keys = {(ref, pin) for ref, pin, _ in changed}
    new_map = [e for e in old_map
               if (str(e.get("ref")), str(e.get("pin"))) not in removed_keys]
    for entry in (out.get("map") or []):
        if not isinstance(entry, dict):
            continue
        ref = str(entry.get("ref"))
        if ref in sym_positions:
            # Record the symbol anchor so a later revision can audit where the
            # first revision placed its parts on P2.
            sx, sy = sym_positions[ref]
            entry = {**entry, "x": float(sx), "y": float(sy)}
        new_map.append(entry)
    atomic_write_text(map_path,
                      json.dumps(new_map, ensure_ascii=False, indent=2))

    # PCB: add the new components in free space around the existing layout.
    pcb_positions = _place_added_pcb(board_before, board_after, catalog)
    parts = []
    for ref in added:
        inst = after_instances[ref]
        rp = runtime_parts[inst["lcsc"]]
        pos = pcb_positions[ref]
        parts.append({"ref": ref, "x": pos.x, "y": pos.y,
                      "libraryUuid": _runtime_field(rp, "library_uuid"),
                      "deviceUuid": _runtime_field(rp, "device_uuid"),
                      "pins": _pins_of(board_after, ref)})
    pjob = {"parts": parts,
            "changes": [{"ref": ref, "pin": pin, "net": net}
                        for ref, pin, net in changed]}
    pout = adapter.invoke(eda.session,
                          PCB_ADD_JS.replace("__JOB__",
                                             json.dumps(pjob,
                                                        ensure_ascii=False)),
                          timeout_ms=180_000)
    if not isinstance(pout, dict):
        raise EdaError("增量 PCB 补丁返回异常")
    if pout.get("errors"):
        raise EdaError("增量 PCB 补丁失败: "
                       + "; ".join(str(e) for e in pout["errors"][:5]))
    for pad in pout.get("pads") or []:
        shape = pad.pop("shape", None)
        geom = pad_geometry(shape)
        if geom is None:
            raise EdaError(f"pad shape {pad_shape_type(shape)}: "
                           f"{pad.get('ref')}.{pad.get('pin')}")
        pad["w"], pad["h"] = geom

    # Recreate the USB-C NO_WIRES keepouts from the full PCB pad map so the
    # editor router cannot run copper under the connector.
    allpads = adapter.invoke(eda.session, ALL_PADS_JS, timeout_ms=120_000)
    keepouts = _usb_keepouts(board_after,
                             (allpads or {}).get("pads") if isinstance(allpads, dict) else None)
    rout = adapter.invoke(eda.session,
                          emit_editor_autoroute_js(board_after, keepouts),
                          timeout_ms=300_000)
    if not isinstance(rout, dict):
        raise EdaError("编辑器自动布线返回异常")
    if rout.get("errors"):
        raise EdaError("USB 禁布区/自动布线错误: "
                       + "; ".join(str(e) for e in rout["errors"][:5]))
    if rout.get("error"):
        raise EdaError(f"编辑器自动布线失败: {rout['error']}")
    if rout.get("state") != "completed":
        raise EdaError(f"编辑器自动布线未完成: state={rout.get('state')}")
    # Record only keepouts the editor actually created (the JS reports this),
    # not merely the rectangles we asked for.
    created = rout.get("createdKeepouts")
    created = int(created) if isinstance(created, (int, float)) \
        and not isinstance(created, bool) else 0
    if created != len(keepouts):
        raise EdaError(
            f"USB 禁布区未全部创建（{created}/{len(keepouts)}），"
            "拒绝在无保护的情况下自动布线")
    rats = rout.get("rats") or []
    return {"schematic": out, "pcb": pout, "autoroute": rout,
            "keepouts": keepouts, "keepouts_created": created,
            "rats": rats, "used_editor_fallback": True}


def _usb_keepouts(board_doc: dict, pads) -> list[dict]:
    """Body + inter-pad gap NO_WIRES rectangles (same as ``new``).

    Fail closed when the board has a USB connector but the pad map is missing
    or carries none of its pads: an empty list would silently let the editor
    router run copper under the connector.
    """
    from ..pcbgen.writer import (_usb_gap_keepouts as gap_rects,
                                 _usb_keepouts as body_rects, _usb_refs)

    usb_refs = _usb_refs(board_doc)
    if not usb_refs:
        return []
    raw = [p for p in (pads or []) if isinstance(p, dict)]
    usb_pads = [p for p in raw if p.get("ref") in usb_refs]
    if not usb_pads:
        raise EdaError(
            "USB 连接器焊盘数据缺失（allpads 为空或缺少 USB 焊盘），"
            "无法重建禁布区")
    # A partial pad map would make the body rectangle smaller than the real
    # connector, so the router could still run copper under the uncovered
    # part. Fail closed on any USB ref that reports too few pads.
    counts: dict[str, int] = {}
    for pad in usb_pads:
        ref = pad.get("ref")
        counts[ref] = counts.get(ref, 0) + 1
    short = {ref: n for ref, n in counts.items() if n < 12}
    if short:
        detail = ", ".join(f"{ref}={n}" for ref, n in sorted(short.items()))
        raise EdaError(
            f"USB 连接器焊盘不完整（{detail} < 12），无法安全重建本体禁布区")
    clean = []
    for pad in raw:
        geom = pad_geometry(pad.get("shape"))
        w = h = None
        if geom is not None:
            w, h = geom
        if pad.get("ref") in usb_refs and geom is None:
            # Without pad extents the gap protection cannot be built; fail
            # closed instead of letting the router graze the shell pad.
            raise EdaError(f"USB 焊盘几何无法识别: {pad.get('ref')}")
        clean.append({"ref": pad.get("ref"), "x": pad.get("x"),
                      "y": pad.get("y"), "w": w, "h": h,
                      "net": pad.get("net")})
    keepouts = body_rects(board_doc, clean) + gap_rects(board_doc, clean)
    if not keepouts:
        raise EdaError("USB 连接器禁布区为空，拒绝在无保护的情况下自动布线")
    return keepouts
