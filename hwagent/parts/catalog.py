"""Provenance-tagged part catalog (design §7 lib_query, §5.13 L2)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..errors import DesignError

LCSC_RE = re.compile(r"^C\d{3,}$")
REQUIRED = ("key", "lcsc", "mpn", "kind", "package", "price_cny",
            "price_source", "source", "verified_at")


class Catalog:
    def __init__(self, doc: dict):
        self.doc = doc
        self.entries: dict[str, dict] = doc.get("entries") or {}

    @classmethod
    def load(cls, path: str | Path) -> "Catalog":
        p = Path(path)
        if not p.exists():
            raise DesignError(f"器件目录不存在: {p}")
        doc = json.loads(p.read_text(encoding="utf-8"))
        cat = cls(doc)
        cat.validate()
        return cat

    def validate(self) -> None:
        for key, part in self.entries.items():
            for field in REQUIRED:
                if field not in part:
                    raise DesignError(f"catalog {key}: 缺少字段 {field}")
            if part["key"] != key:
                raise DesignError(f"catalog {key}: key 字段不一致")
            if not LCSC_RE.match(str(part["lcsc"])):
                raise DesignError(f"catalog {key}: 非法 LCSC {part['lcsc']!r}")
            if part["price_source"] not in ("verified", "estimate", "unavailable"):
                raise DesignError(f"catalog {key}: price_source 非法")

    def get(self, key: str) -> dict:
        if key not in self.entries:
            raise DesignError(f"未知器件键: {key}")
        return self.entries[key]

    def by_lcsc(self, lcsc: str) -> dict | None:
        for part in self.entries.values():
            if part["lcsc"] == lcsc:
                return part
        return None

    def search(self, query: str) -> list[dict]:
        q = query.lower()
        out = []
        for part in self.entries.values():
            hay = " ".join(str(part.get(k, "")) for k in
                           ("key", "lcsc", "mpn", "name", "package")).lower()
            if q in hay:
                out.append(part)
        return sorted(out, key=lambda p: p["key"])

    def keys(self) -> set[str]:
        return set(self.entries)

    def pin_numbers(self, key: str) -> set[str]:
        part = self.get(key)
        pins = part.get("pins") or []
        if pins:
            return {str(p) for p in pins}
        out: set[str] = set()
        for v in (part.get("pin_map") or {}).values():
            if isinstance(v, list):
                out.update(str(x) for x in v)
            else:
                out.add(str(v))
        return out
