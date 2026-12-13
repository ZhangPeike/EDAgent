"""Deterministic part selection with alternatives (BOM fallback)."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..circuits.base import PartReq
from ..errors import DesignError
from .catalog import Catalog


@dataclass
class SelectedPart:
    req: PartReq
    part: dict
    alternatives: list[dict] = field(default_factory=list)


@dataclass
class Selection:
    parts: dict[str, SelectedPart]
    warnings: list[str] = field(default_factory=list)

    def bom(self) -> list[dict]:
        rows = []
        for ref, sel in sorted(self.parts.items()):
            p = sel.part
            rows.append({"ref": ref, "lcsc": p["lcsc"], "mpn": p["mpn"],
                         "name": p.get("name", ""), "package": p["package"],
                         "qty": 1, "price_cny": p["price_cny"],
                         "price_source": p["price_source"]})
        return rows

    def total_cost_cny(self) -> float:
        return round(sum(sel.part["price_cny"] for sel in self.parts.values()), 4)


def _score(part: dict) -> tuple:
    verified = 0 if part.get("source", "").startswith("lceda-pro") else 1
    price = part.get("price_cny")
    price = price if isinstance(price, (int, float)) else 1e9
    package_pref = 0 if str(part.get("package", "")).startswith(("0805", "SOT", "SOIC",
                                                                 "SOP", "USB", "HDR")) else 1
    return (verified, price, package_pref, part["lcsc"])


def select(reqs: list[PartReq], catalog: Catalog) -> Selection:
    parts: dict[str, SelectedPart] = {}
    warnings: list[str] = []
    for req in reqs:
        chosen = catalog.get(req.key)
        # Equivalents are explicit data, never "any part of the same kind".
        alternatives = [catalog.get(k) for k in chosen.get("alternatives", [])]
        alternatives = sorted(alternatives, key=_score)
        if chosen.get("price_source") != "verified":
            warnings.append(
                f"{req.ref} {chosen['lcsc']}: 价格来源={chosen['price_source']}，成本为估算")
        parts[req.ref] = SelectedPart(req=req, part=chosen,
                                      alternatives=alternatives)
    return Selection(parts=parts, warnings=warnings)
