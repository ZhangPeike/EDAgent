"""Optional live lib_query refresh. Cache only; never mutates the catalog."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from ..fsutil import atomic_write_text


class LibQueryAdapter(Protocol):
    def lib_search(self, query: str) -> list[dict]: ...
    def lib_get_by_lcsc(self, lcsc: str) -> dict | None: ...


# --------------------------------------------------------------------------- live
SEARCH_JS = r"""
const items = await eda.lib_Device.search(__KEY__, undefined, undefined, undefined, __N__, 1);
return (items || []).map(d => {
  const p = d.otherProperty || {};
  const sym = d.symbol || {};
  const fp = d.footprint || {};
  return {
    uuid: d.uuid,
    library_uuid: d.libraryUuid,
    name: d.name || '',
    symbol_name: sym.name || d.symbolName || '',
    symbol_uuid: sym.uuid || d.symbolUuid || '',
    footprint_name: fp.name || d.footprintName || '',
    footprint_uuid: fp.uuid || d.footprintUuid || '',
    supplier_id: p['Supplier ID'] || p['supplierId'] || d.supplierId || '',
    mpn: p['Manufacturer Part'] || p['MPN'] || '',
    package: p['Package'] || p['封装'] || '',
    description: d.description || '',
  };
});
"""

BY_LCSC_JS = r"""
const d = await eda.lib_Device.getByLcscIds(__LCSC__);
if (!d) return null;
const p = d.otherProperty || {};
const sym = d.symbol || {};
const fp = d.footprint || {};
return {
  uuid: d.uuid,
  library_uuid: d.libraryUuid,
  name: d.name || '',
  symbol_name: sym.name || d.symbolName || '',
  symbol_uuid: sym.uuid || d.symbolUuid || '',
  footprint_name: fp.name || d.footprintName || '',
  footprint_uuid: fp.uuid || d.footprintUuid || '',
  supplier_id: p['Supplier ID'] || p['supplierId'] || d.supplierId || d.supplierId || '',
  mpn: p['Manufacturer Part'] || p['MPN'] || '',
  package: p['Package'] || p['封装'] || '',
};
"""

GEOMETRY_JS = r"""
const g = await eda.lib_Symbol.getGeometry(__SYM__, __LIB__);
if (!g) return null;
const pins = (g.pins || []).map(p => ({x: p.x, y: p.y, side: p.side}));
return {bbox: g.bbox || null, pins};
"""


def _clean(env: dict) -> dict:
    env.pop("ELECTRON_RUN_AS_NODE", None)
    return env


class LcedaLibQuery:
    """Read-only live library query through the editor CLI.

    Never mutates the catalog; callers persist verified rows explicitly.
    """

    def __init__(self, adapter=None) -> None:
        self._adapter = adapter
        self._session: str | None = None

    def open(self) -> str:
        if self._adapter is None:
            from ..eda.lceda import LcedaAdapter
            self._adapter = LcedaAdapter()
        if not getattr(self._adapter, "available", False):
            raise RuntimeError("嘉立创EDA CLI 不可用")
        self._session = self._adapter.open_bare()
        return self._session

    def close(self) -> None:
        if self._session is not None and self._adapter is not None:
            try:
                self._adapter.close(self._session)
            finally:
                self._session = None

    def _invoke(self, js: str, timeout_ms: int = 120_000):
        if self._session is None:
            raise RuntimeError("会话未打开")
        return self._adapter.invoke(self._session, js, timeout_ms=timeout_ms)

    def search(self, query: str, items: int = 20) -> list[dict]:
        js = SEARCH_JS.replace("__KEY__", json.dumps(query)).replace("__N__", str(int(items)))
        raw = self._invoke(js)
        if not isinstance(raw, list):
            raise RuntimeError(f"在线搜索返回异常: {raw!r}")
        return [d for d in raw if isinstance(d, dict)]

    def by_lcsc(self, lcsc: str) -> dict | None:
        raw = self._invoke(BY_LCSC_JS.replace("__LCSC__", json.dumps(lcsc)))
        return raw if isinstance(raw, dict) else None

    def pin_geometry(self, symbol_uuid: str, library_uuid: str) -> list[dict]:
        js = (GEOMETRY_JS.replace("__SYM__", json.dumps(symbol_uuid))
              .replace("__LIB__", json.dumps(library_uuid)))
        raw = self._invoke(js)
        if not isinstance(raw, dict):
            return []
        return [p for p in (raw.get("pins") or []) if isinstance(p, dict)]


def refresh_cache(adapter: LibQueryAdapter, lcsc_ids: list[str],
                  cache_path: str | Path) -> dict:
    results: dict[str, dict] = {}
    for lcsc in lcsc_ids:
        try:
            part = adapter.lib_get_by_lcsc(lcsc)
        except Exception as e:  # noqa: BLE001 - cache best effort
            results[lcsc] = {"lcsc": lcsc, "error": str(e)[:200]}
            continue
        if part:
            results[lcsc] = dict(part, lcsc=lcsc)
        else:
            results[lcsc] = {"lcsc": lcsc, "error": "not found"}
    out = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "results": results}
    atomic_write_text(Path(cache_path),
                      json.dumps(out, ensure_ascii=False, indent=2))
    return out
