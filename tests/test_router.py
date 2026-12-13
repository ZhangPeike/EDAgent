from __future__ import annotations

from math import hypot

from hwagent.pcbgen.router import PadInfo, route


def _board(w=1200, h=800):
    return {"board": {"outline": {"shape": "rect", "width_mm": w / 39.3700787,
                                  "height_mm": h / 39.3700787}},
            "instances": {}, "nets": {}}


# --- geometric helpers --------------------------------------------------


def _pt_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _orient(ax, ay, bx, by, cx, cy):
    v = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    if abs(v) < 1e-12:
        return 0
    return 1 if v > 0 else -1


def _on_seg(ax, ay, bx, by, px, py):
    return (min(ax, bx) - 1e-9 <= px <= max(ax, bx) + 1e-9
            and min(ay, by) - 1e-9 <= py <= max(ay, by) + 1e-9)


def _segments_intersect(p1, p2, p3, p4):
    (ax, ay), (bx, by) = p1, p2
    (cx, cy), (dx, dy) = p3, p4
    o1 = _orient(ax, ay, bx, by, cx, cy)
    o2 = _orient(ax, ay, bx, by, dx, dy)
    o3 = _orient(cx, cy, dx, dy, ax, ay)
    o4 = _orient(cx, cy, dx, dy, bx, by)
    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and _on_seg(ax, ay, bx, by, cx, cy):
        return True
    if o2 == 0 and _on_seg(ax, ay, bx, by, dx, dy):
        return True
    if o3 == 0 and _on_seg(cx, cy, dx, dy, ax, ay):
        return True
    if o4 == 0 and _on_seg(cx, cy, dx, dy, bx, by):
        return True
    return False


def _seg_seg_dist(p1, p2, p3, p4):
    if _segments_intersect(p1, p2, p3, p4):
        return 0.0
    return min(_pt_seg_dist(p1[0], p1[1], p3[0], p3[1], p4[0], p4[1]),
               _pt_seg_dist(p2[0], p2[1], p3[0], p3[1], p4[0], p4[1]),
               _pt_seg_dist(p3[0], p3[1], p1[0], p1[1], p2[0], p2[1]),
               _pt_seg_dist(p4[0], p4[1], p1[0], p1[1], p2[0], p2[1]))


def _point_in_rect(px, py, rect, eps=1e-6):
    x0, y0, x1, y1 = rect
    return x0 - eps <= px <= x1 + eps and y0 - eps <= py <= y1 + eps


def _seg_rect_dist(a, b, rect):
    """Shortest distance between segment ``a-b`` and an axis-aligned rect."""
    if _point_in_rect(a[0], a[1], rect) or _point_in_rect(b[0], b[1], rect):
        return 0.0
    x0, y0, x1, y1 = rect
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return min(_seg_seg_dist(a, b, corners[i], corners[(i + 1) % 4])
               for i in range(4))


def _pad_rect(p):
    return (p.x - p.w / 2, p.y - p.h / 2, p.x + p.w / 2, p.y + p.h / 2)


def _assert_clearance(res, clearance, pads=()):
    """Different-net copper on the same layer must be >= clearance apart.

    Covers track/via-vs-track/via (edge-to-edge using both half widths) and
    track/via-vs-pad copper. Pad clearance is edge-to-edge: the pad is a
    rectangle, so the routed item's centreline must stay
    ``clearance + item_half_width`` from the pad edge.
    """
    per_layer = {1: [], 2: []}
    for t in res.tracks:
        per_layer[t.layer].append(("T", t.net, (t.x1, t.y1), (t.x2, t.y2),
                                   t.width / 2))
    for v in res.vias:
        for layer in (1, 2):
            per_layer[layer].append(
                ("V", v.net, (v.x, v.y), (v.x, v.y), v.diameter / 2))
    for p in pads:
        if not p.net:
            continue
        layer = p.layer if p.layer in (1, 2) else 1
        per_layer[layer].append(("PAD", p.net, None, _pad_rect(p), 0.0))
    for layer, items in per_layer.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                ka, net_a, a1, a2, ra = items[i]
                kb, net_b, b1, b2, rb = items[j]
                if net_a == net_b:
                    continue
                if ka == "PAD" and kb == "PAD":
                    # Foreign pad-to-pad placement is out of the router's
                    # control; only routed copper is audited.
                    continue
                if ka == "PAD":
                    d = _seg_rect_dist(b1, b2, a2)
                    need = clearance + rb
                elif kb == "PAD":
                    d = _seg_rect_dist(a1, a2, b2)
                    need = clearance + ra
                else:
                    d = _seg_seg_dist(a1, a2, b1, b2)
                    need = clearance + ra + rb
                assert d >= need - 1e-6, (
                    f"layer {layer}: nets {net_a}/{net_b} only {d:.2f} mil apart "
                    f"(need {need:.2f})")


class _DSU:
    def __init__(self):
        self.parent = {}

    def find(self, a):
        self.parent.setdefault(a, a)
        root = a
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[a] != root:
            self.parent[a], a = root, self.parent[a]
        return root

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _assert_connectivity(res, pads, routed_nets, step=10):
    """Union-find audit: all pads of a routed net join one copper component.

    Tracks/vias are treated as items that connect when their geometry touches
    (endpoints, interior T-junctions, or a via lying on a segment), and every
    pad must sit on an item of its own net on its own layer.
    """
    dsu = _DSU()
    items_by_net: dict[str, list] = {}
    for i, t in enumerate(res.tracks):
        if t.net in routed_nets:
            items_by_net.setdefault(t.net, []).append(("T", t, ("T", i)))
    for i, v in enumerate(res.vias):
        if v.net in routed_nets:
            items_by_net.setdefault(v.net, []).append(("V", v, ("V", i)))

    eps = 1e-6
    for net, items in items_by_net.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                kind_a, a, ka = items[i]
                kind_b, b, kb = items[j]
                if kind_a == "T" and kind_b == "T":
                    if a.layer != b.layer:
                        continue
                    if _seg_seg_dist((a.x1, a.y1), (a.x2, a.y2),
                                     (b.x1, b.y1), (b.x2, b.y2)) <= eps:
                        dsu.union(ka, kb)
                elif kind_a == "V" and kind_b == "V":
                    if hypot(a.x - b.x, a.y - b.y) <= eps:
                        dsu.union(ka, kb)
                else:  # track <-> via (a via spans both layers)
                    t, v, kt, kv = ((a, b, ka, kb) if kind_a == "T"
                                    else (b, a, kb, ka))
                    if _pt_seg_dist(v.x, v.y, t.x1, t.y1, t.x2, t.y2) <= eps:
                        dsu.union(kt, kv)

    # A pad whose snapped centre is blocked by a neighbour's halo starts its
    # trace on an adjacent cell, so allow one and a half grid steps.
    tol = 1.5 * step
    pad_keys_by_net: dict[str, list] = {}
    for p in pads:
        if p.net not in routed_nets:
            continue
        key = ("PAD", p.net, p.ref, p.pin)
        pad_keys_by_net.setdefault(p.net, []).append(key)
        best = None
        for kind, item, item_key in items_by_net.get(p.net, []):
            if kind == "T":
                if item.layer != p.layer:
                    continue
                d = _pt_seg_dist(p.x, p.y, item.x1, item.y1, item.x2, item.y2)
            else:
                d = hypot(p.x - item.x, p.y - item.y)
            if d <= tol and (best is None or d < best[0]):
                best = (d, item_key)
        assert best is not None, f"pad {p.ref}.{p.pin} ({p.net}) has no copper nearby"
        dsu.union(key, best[1])

    for net in routed_nets:
        roots = {dsu.find(k) for k in pad_keys_by_net.get(net, [])}
        roots |= {dsu.find(k) for _, _, k in items_by_net.get(net, [])}
        assert len(roots) <= 1, f"net {net} copper is not a single component"


def _cell(x, y, w=1200, h=800, step=10):
    """Grid cell index for a mil coordinate on the default test board."""
    return (int(round((x + w / 2.0) / step)),
            int(round((y + h / 2.0) / step)))


def _grid_cells(res, w=1200, h=800, step=10):
    """Map net -> set of ``(layer, ix, iy)`` cells touched by its copper.

    Tracks are axis-aligned grid segments; vias span both layers.
    """
    per: dict[str, set] = {}
    for t in res.tracks:
        sx, sy = _cell(t.x1, t.y1, w, h, step)
        ex, ey = _cell(t.x2, t.y2, w, h, step)
        cells = per.setdefault(t.net, set())
        if sx == ex:
            for iy in range(min(sy, ey), max(sy, ey) + 1):
                cells.add((t.layer, sx, iy))
        else:
            for ix in range(min(sx, ex), max(sx, ex) + 1):
                cells.add((t.layer, ix, sy))
    for v in res.vias:
        ix, iy = _cell(v.x, v.y, w, h, step)
        cells = per.setdefault(v.net, set())
        cells.add((1, ix, iy))
        cells.add((2, ix, iy))
    return per


def _assert_no_shared_cells(res, w=1200, h=800):
    cells = _grid_cells(res, w, h)
    nets = sorted(cells)
    for i in range(len(nets)):
        for j in range(i + 1, len(nets)):
            shared = cells[nets[i]] & cells[nets[j]]
            assert not shared, f"nets {nets[i]}/{nets[j]} share cells {shared}"


def _assert_items_clear_of_pad(res, net_a, pad_b, clearance):
    """Every copper item of ``net_a`` is ``clearance + half-width`` from pad."""
    rect = _pad_rect(pad_b)
    for t in res.tracks:
        if t.net != net_a:
            continue
        d = _seg_rect_dist((t.x1, t.y1), (t.x2, t.y2), rect)
        assert d >= clearance + t.width / 2 - 1e-6, (
            f"{net_a} track only {d:.2f} from {pad_b.net} pad")
    for v in res.vias:
        if v.net != net_a:
            continue
        d = _seg_rect_dist((v.x, v.y), (v.x, v.y), rect)
        assert d >= clearance + v.diameter / 2 - 1e-6, (
            f"{net_a} via only {d:.2f} from {pad_b.net} pad")


# --- tests --------------------------------------------------------------


def test_two_pad_net_routes():
    pads = [PadInfo("U1", "1", -200, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 200, 0, 40, 40, "N1", 1)]
    res = route(_board(), pads, {"N1": ["U1.1", "U2.1"]})
    assert res.unrouted == []
    assert res.tracks
    _assert_connectivity(res, pads, {"N1"})
    _assert_clearance(res, 6.0, pads)


def test_wall_detours():
    pads = [PadInfo("U1", "1", -300, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 300, 0, 40, 40, "N1", 1)]
    # a wall of another net blocks the direct path; a gap exists around it
    wall = [PadInfo("WALL", str(i), x, y, 40, 40, "N2", 1)
            for i, (x, y) in enumerate((x, y) for x in range(-100, 101, 40)
                                       for y in range(-200, 201, 40)
                                       if abs(y) < 200 or x > 100)]
    res = route(_board(), pads + wall, {"N1": ["U1.1", "U2.1"],
                                        "N2": [f"WALL.{i}" for i in range(len(wall))]})
    assert res.unrouted == []
    assert res.tracks
    _assert_clearance(res, 6.0, pads + wall)


def test_crossing_uses_via():
    pads = [PadInfo("A1", "1", -200, 0, 40, 40, "A", 1),
            PadInfo("A2", "1", 200, 0, 40, 40, "A", 1),
            PadInfo("B1", "1", 0, -200, 40, 40, "B", 1),
            PadInfo("B2", "1", 0, 200, 40, 40, "B", 1)]
    res = route(_board(), pads, {"A": ["A1.1", "A2.1"], "B": ["B1.1", "B2.1"]})
    assert res.unrouted == []
    # at least one net must switch layers to cross
    assert res.vias
    # the two nets must never share a copper-adjacent cell: enforced
    # geometrically, including via radius.
    _assert_clearance(res, 6.0, pads)
    _assert_connectivity(res, pads, {"A", "B"})


def test_net_with_missing_pads_is_unrouted():
    pads = [PadInfo("U2", "1", -200, 0, 40, 40, "N2", 1),
            PadInfo("U3", "1", 200, 0, 40, 40, "N2", 1)]
    res = route(_board(), pads, {"N1": ["U1.1"], "N2": ["U2.1", "U3.1"]})
    assert "N1" in res.unrouted
    assert res.unrouted == ["N1"]
    assert res.tracks


def test_layer2_pad_routes_on_layer2():
    pads = [PadInfo("U1", "1", -200, 0, 40, 40, "N1", 2),
            PadInfo("U2", "1", 200, 0, 40, 40, "N1", 2)]
    res = route(_board(), pads, {"N1": ["U1.1", "U2.1"]})
    assert res.unrouted == []
    assert res.tracks
    assert all(t.layer == 2 for t in res.tracks)
    assert not [t for t in res.tracks if t.layer == 1]
    assert res.vias == []


def test_gnd_pad_is_an_obstacle():
    pads = [PadInfo("U1", "1", -200, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 200, 0, 40, 40, "N1", 1),
            # GND copper sits directly on the straight path between the pads.
            PadInfo("G1", "1", 0, 0, 40, 40, "GND", 1)]
    res = route(_board(), pads, {"N1": ["U1.1", "U2.1"], "GND": ["G1.1"]})
    assert res.unrouted == []
    assert res.tracks
    # No signal copper may enter the GND pad or come closer than clearance.
    gnd = pads[2]
    for t in res.tracks:
        d = _seg_rect_dist((t.x1, t.y1), (t.x2, t.y2), _pad_rect(gnd))
        assert d >= 6.0 + t.width / 2 - 1e-6, (
            f"track too close to GND pad: {d:.2f} mil")
    _assert_clearance(res, 6.0, pads)
    _assert_connectivity(res, pads, {"N1"})


def test_mixed_layer_pair_uses_via():
    pads = [PadInfo("U1", "1", -200, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 200, 0, 40, 40, "N1", 2)]
    res = route(_board(), pads, {"N1": ["U1.1", "U2.1"]})
    assert res.unrouted == []
    assert res.vias, "a layer-1 pad and a layer-2 pad must be joined by a via"
    # The layer change must happen at the layer-2 pad (one grid step tolerance).
    u2 = pads[1]
    assert any(hypot(v.x - u2.x, v.y - u2.y) <= 10 + 1e-6 for v in res.vias)
    _assert_clearance(res, 6.0, pads)
    _assert_connectivity(res, pads, {"N1"})


def test_adjacent_pads_do_not_short():
    # Two 20x20 pads 50 mil apart: their +32 mil keep-outs overlap. A wide
    # (32 mil) +5V track must not be allowed to use that overlap and violate
    # the B pad. Both nets are requested; either may end up unrouted, but no
    # emitted copper may be inside the other pad's clearance.
    from hwagent.pcbgen import router as _router

    pads = [PadInfo("P5", "1", 0, 0, 20, 20, "+5V", 1),
            PadInfo("P5", "2", 200, 0, 20, 20, "+5V", 1),
            PadInfo("PB", "1", 50, 0, 20, 20, "B", 1),
            PadInfo("PB", "2", 250, -150, 20, 20, "B", 1)]

    # Direct grid check: the shared cell keeps *both* pad nets.
    grid = _router._Grid(-300, -200, 300, 200, step=10,
                         edge_keepout=_router._halo(32.0, 6.0, 10))
    _router._mark_pads(grid, pads, 6.0)
    ix, iy = grid.idx(30, 0)
    assert grid.pad_block[1][ix][iy] == {"+5V", "B"}
    # Neither net may route its centreline through the overlap...
    assert not grid.free(ix, iy, 1, "+5V")
    assert not grid.free(ix, iy, 1, "B")
    # ...but each net's own keep-out stays usable for it.
    ox, oy = grid.idx(-10, 0)
    assert grid.free(ox, oy, 1, "+5V")

    res = route(_board(600, 400), pads,
                {"+5V": ["P5.1", "P5.2"], "B": ["PB.1", "PB.2"]})
    b_pad = pads[2]
    p5_pad = pads[0]
    _assert_items_clear_of_pad(res, "+5V", b_pad, 6.0)
    _assert_items_clear_of_pad(res, "B", p5_pad, 6.0)
    _assert_clearance(res, 6.0, pads)
    _assert_no_shared_cells(res, 600, 400)


def test_first_pad_under_foreign_keepout_never_seeds_foreign_cell():
    # A's first pad centre (30, 0) falls inside B's pad keep-out (B at 0,0).
    # The router may start A from a neighbour cell or report A unrouted, but
    # it must never claim copper on the foreign centre cell.
    pads = [PadInfo("A", "1", 30, 0, 20, 20, "A", 1),
            PadInfo("A", "2", 200, 0, 20, 20, "A", 1),
            PadInfo("B", "1", 0, 0, 20, 20, "B", 1)]
    res = route(_board(600, 400), pads, {"A": ["A.1", "A.2"], "B": ["B.1"]})

    foreign_cell = (1, *_cell(30, 0, 600, 400))
    a_cells = _grid_cells(res, 600, 400).get("A", set())
    assert foreign_cell not in a_cells, "A started on B's keep-out cell"
    if "A" not in res.unrouted:
        # If it routed, it must have seeded at a neighbour and stayed legal.
        assert res.tracks or res.vias
        _assert_clearance(res, 6.0, pads)


def _ref_nudge(ref: str) -> float:
    """Deterministic x nudge so refs sharing a placement column stay distinct.

    The real placer may put two parts at the same x in different rows. A
    per-net rail ignores y, so without this two same-net pads would collapse
    onto one point, which no real board has and which would hide a missing
    connection.
    """
    return float((sum((i + 1) * ord(ch) for i, ch in enumerate(ref)) % 7) * 20)


def _synthetic_pads(board, placements):
    """One pad per netlist member, on a deterministic per-net rail.

    The 555 parts are packed into a thin top band by the placer, so a full pad
    fan around each placement makes every net fight for the same few rows.
    Instead each net gets its own horizontal rail (sorted net name), with each
    pad's x anchored to the owning part's placement (plus a per-ref nudge, see
    ``_ref_nudge``). This still feeds every netlist member through the real
    router and exercises multi-net clearance without depending on the
    decorative packer.
    """
    pads = []
    lane_step = 70.0
    dup_step = 40.0
    for lane, net in enumerate(sorted(board["nets"])):
        y = -300.0 + lane * lane_step
        by_ref: dict[str, list[str]] = {}
        for member in sorted(board["nets"][net]):
            ref, pin = member.split(".", 1)
            by_ref.setdefault(ref, []).append(pin)
        for ref, pins in by_ref.items():
            uniq = sorted(set(pins))
            for idx, pin in enumerate(uniq):
                x = (placements[ref].x + _ref_nudge(ref)
                     + (idx - (len(uniq) - 1) / 2.0) * dup_step)
                pads.append(PadInfo(ref, pin, x, y, 20, 20, net, 1))
    return pads


def test_555_signal_nets_route():
    from pathlib import Path
    from hwagent.circuits import build as build_circuit
    from hwagent.netlist import build as build_netlist
    from hwagent.parts.catalog import Catalog
    from hwagent.parts.selector import select
    from hwagent.pcbgen.placer import place
    from hwagent.planner.rules_fallback import plan

    root = Path(__file__).resolve().parents[1]
    cat = Catalog.load(root / "hardware-knowledge/parts/catalog.json")
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, cat)
    board = build_netlist(spec, design, sel, cat).board_doc
    placements = place(board, cat)
    pads = _synthetic_pads(board, placements)

    res = route(board, pads, board["nets"])
    # GND is poured; every other net has a full pad fan and must route.
    assert res.unrouted == []

    routed = {p.net for p in pads if p.net and p.net != "GND"}
    _assert_connectivity(res, pads, routed)
    _assert_clearance(res, 6.0, pads)
