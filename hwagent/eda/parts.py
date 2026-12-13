"""Resolve LCSC ids to live library symbols/footprints in the open session."""
from __future__ import annotations

import json
from dataclasses import dataclass

from .base import EdaError

# ``getByLcscIds`` returns a device summary whose ``symbolName`` is commonly
# empty in this editor, so ``symbol_name`` deliberately falls back to the
# device ``name`` (see the assignment below). That name is what
# ``sch_SourcePrimitiveComponent.add`` resolves against together with
# ``libraryUuid``, so it is the placement name.
RESOLVE_JS = r"""
const ids = __IDS__;
const out = {};
for (const c of ids) {
  const d = await eda.lib_Device.getByLcscIds(c);
  if (!d) { out[c] = null; continue; }
  const p = d.otherProperty || {};
  const symbolUuid = d.symbolUuid || (d.symbol && d.symbol.uuid);
  // DRC NETOBJECTONGRID requires every pin connection point on the 5-unit
  // grid. Symbols can have pins 1..4 units off their anchor, so derive the
  // anchor nudge that puts all pins on the grid.
  let alignX = 0, alignY = 0;
  try {
    const geom = await eda.lib_Symbol.getGeometry(symbolUuid, d.libraryUuid);
    const pins = (geom && geom.pins) || [];
    const residue = (vals) => {
      let r = null;
      for (const v of vals) {
        const m = ((v % 5) + 5) % 5;
        if (r === null) r = m;
        else if (Math.abs(r - m) > 1e-6) return null;
      }
      return r;
    };
    const rx = residue(pins.map(x => x.x));
    const ry = residue(pins.map(x => x.y));
    if (rx !== null) alignX = (5 - rx) % 5;
    if (ry !== null) alignY = (5 - ry) % 5;
  } catch (e) { alignX = 0; alignY = 0; }
  out[c] = {
    lcsc: c,
    mpn: p['Manufacturer Part'] || d.name || '',
    library_uuid: d.libraryUuid,
    symbol_name: d.name || d.symbolName || (d.symbol && d.symbol.name) || '',
    symbol_uuid: symbolUuid,
    footprint_name: d.footprintName || (d.footprint && d.footprint.name) || '',
    footprint_uuid: d.footprintUuid || (d.footprint && d.footprint.uuid),
    device_uuid: d.uuid,
    align_x: alignX,
    align_y: alignY,
  };
}
return out;
"""


@dataclass(frozen=True)
class RuntimePart:
    lcsc: str
    mpn: str
    library_uuid: str
    symbol_name: str
    symbol_uuid: str
    footprint_name: str
    footprint_uuid: str
    device_uuid: str
    align_x: float = 0.0
    align_y: float = 0.0


_REQUIRED = ("library_uuid", "symbol_name", "symbol_uuid",
             "footprint_uuid", "device_uuid")


def resolve_parts(adapter, session: str, lcscs: list[str]) -> dict[str, RuntimePart]:
    ids = sorted(set(lcscs))
    raw = adapter.invoke(session, RESOLVE_JS.replace("__IDS__", json.dumps(ids)),
                         timeout_ms=120_000)
    if not isinstance(raw, dict):
        raise EdaError(f"在线库查询返回异常: {raw!r}")
    out: dict[str, RuntimePart] = {}
    for lcsc in ids:
        d = raw.get(lcsc)
        if not isinstance(d, dict):
            raise EdaError(f"{lcsc}: 在线库未找到可放置的符号")
        missing = [k for k in _REQUIRED if not d.get(k)]
        if missing:
            raise EdaError(
                f"{lcsc}: 在线库缺少必要字段 {', '.join(missing)}")
        out[lcsc] = RuntimePart(
            lcsc=lcsc,
            mpn=d.get("mpn") or "",
            library_uuid=d["library_uuid"],
            symbol_name=d["symbol_name"],
            symbol_uuid=d["symbol_uuid"],
            footprint_name=d.get("footprint_name") or "",
            footprint_uuid=d["footprint_uuid"],
            device_uuid=d["device_uuid"],
            align_x=float(d.get("align_x") or 0.0),
            align_y=float(d.get("align_y") or 0.0),
        )
    return out
