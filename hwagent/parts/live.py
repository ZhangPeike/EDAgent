"""Optional live lib_query refresh. Cache only; never mutates the catalog."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from ..fsutil import atomic_write_text
import json


class LibQueryAdapter(Protocol):
    def lib_search(self, query: str) -> list[dict]: ...
    def lib_get_by_lcsc(self, lcsc: str) -> dict | None: ...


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
