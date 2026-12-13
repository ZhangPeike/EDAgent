"""Deterministic placement: connectors on edges, then shelf/scan packing."""
from __future__ import annotations

from dataclasses import dataclass

from ..eda.base import mm_to_mil
from ..errors import DesignError
from .sizes import package_size_mil


@dataclass(frozen=True)
class Placement:
    ref: str
    x: float
    y: float
    rotation: float = 0.0
    layer: int = 1


def _overlap(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _box(p: Placement, w: float, h: float):
    return (p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2)


EDGE_MARGIN = 20.0  # mil between an anchored courtyard and the board outline
_TOL = 1e-6


def _check_anchored(ref: str, box, bounds, occupied) -> None:
    """Fail closed if an edge-anchored courtyard leaves the outline or overlaps.

    ``bounds`` is the board rectangle ``(x0, y0, x1, y1)`` in mil. Anchored
    parts must keep ``EDGE_MARGIN`` clearance from every board edge.
    """
    x0, y0, x1, y1 = bounds
    fits = (box[0] >= x0 + EDGE_MARGIN - _TOL
            and box[2] <= x1 - EDGE_MARGIN + _TOL
            and box[1] >= y0 + EDGE_MARGIN - _TOL
            and box[3] <= y1 - EDGE_MARGIN + _TOL)
    if not fits:
        raise DesignError(
            f"{ref}: 锚定封装 {box[2] - box[0]:.1f}x{box[3] - box[1]:.1f} mil "
            f"超出板框（需距边缘至少 {EDGE_MARGIN:.0f} mil）")
    if any(_overlap(box, o) for o in occupied):
        raise DesignError(f"{ref}: 锚定封装与已放置元件重叠")


def place(board_doc: dict, catalog=None) -> dict[str, Placement]:
    outline = board_doc["board"]["outline"]
    if outline.get("shape") == "circle":
        raise DesignError("placer 暂只支持矩形板框")
    w = mm_to_mil(outline["width_mm"])
    h = mm_to_mil(outline["height_mm"])
    x0, y0, x1, y1 = -w / 2, -h / 2, w / 2, h / 2
    margin = 60.0
    inner = (x0 + margin, y0 + margin, x1 - margin, y1 - margin)
    instances = board_doc["instances"]
    sizes = {r: package_size_mil(i.get("package")) for r, i in instances.items()}
    placements: dict[str, Placement] = {}
    occupied = []

    # Connectors/switch anchor to edges first.
    connectors = [r for r, i in instances.items() if i.get("kind") == "connector"]
    switch = [r for r, i in instances.items() if i.get("kind") == "switch"]
    left = [r for r in connectors
            if "USB" in str(instances[r].get("package", "")).upper()]
    right = [r for r in connectors if r not in left]
    bounds = (x0, y0, x1, y1)
    for ref in left[:1]:
        cw, ch = sizes[ref]
        p = Placement(ref, x0 + cw / 2 + EDGE_MARGIN, 0, 0)
        box = _box(p, cw, ch)
        _check_anchored(ref, box, bounds, occupied)
        placements[ref] = p
        occupied.append(box)
    for ref in right[:1]:
        cw, ch = sizes[ref]
        p = Placement(ref, x1 - cw / 2 - EDGE_MARGIN, 0, 0)
        box = _box(p, cw, ch)
        _check_anchored(ref, box, bounds, occupied)
        placements[ref] = p
        occupied.append(box)
    if switch:
        ref = sorted(switch)[0]
        cw, ch = sizes[ref]
        p = Placement(ref, x1 - cw / 2 - EDGE_MARGIN, y0 + ch / 2 + 40, 0)
        box = _box(p, cw, ch)
        _check_anchored(ref, box, bounds, occupied)
        placements[ref] = p
        occupied.append(box)

    rest = [r for r in instances if r not in placements]
    rest.sort(key=lambda r: (-sizes[r][1], r))
    step = 20.0
    for ref in rest:
        cw, ch = sizes[ref]
        found = None
        y = inner[3] - ch / 2
        while y >= inner[1] + ch / 2 and found is None:
            x = inner[0] + cw / 2
            while x <= inner[2] - cw / 2:
                candidate = Placement(ref, x, y, 0)
                box = _box(candidate, cw, ch)
                if (box[0] >= inner[0] and box[2] <= inner[2]
                        and box[1] >= inner[1] and box[3] <= inner[3]
                        and not any(_overlap(box, o) for o in occupied)):
                    found = candidate
                    break
                x += step
            y -= step
        if found is None:
            raise DesignError(f"{ref}: 板框内放不下 {cw}x{ch} mil 封装")
        placements[ref] = found
        occupied.append(_box(found, cw, ch))
    return placements
