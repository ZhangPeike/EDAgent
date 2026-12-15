"""2-layer grid A* maze router.

- 10 mil grid, 6 mil clearance by default.
- GND is not routed (handled by pours); other nets get tracks. GND pads are
  still copper, so they are marked as obstacles on the grid.
- Every pad keep-out is expanded for the widest routing net, so a track of any
  other net can pass without violating clearance.
- Each net is routed as a chain: each next pad connects to the existing tree.
- Clearance is modelled with keep-out halos: every track cell, via and pad
  claims a Chebyshev halo sized from its half-width plus the clearance, so two
  routed nets can never share a copper-adjacent grid cell.
- A board-edge keep-out keeps copper off the outline.
- Pads route on their own layer; layer changes are only made through vias.
- Rip-up/retry with three deterministic net orders; partial results and nets
  that cannot be routed (including netlist nets with <2 pads) are reported
  honestly via RouteResult.unrouted.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from math import ceil, floor

from ..eda.base import mm_to_mil


@dataclass(frozen=True)
class PadInfo:
    ref: str
    pin: str
    x: float
    y: float
    w: float
    h: float
    net: str
    layer: int = 1


@dataclass(frozen=True)
class Track:
    net: str
    layer: int
    x1: float
    y1: float
    x2: float
    y2: float
    width: float


@dataclass(frozen=True)
class Via:
    net: str
    x: float
    y: float
    hole: float = 12
    diameter: float = 24


@dataclass
class RouteResult:
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    unrouted: list[str] = field(default_factory=list)
    used_editor_fallback: bool = False


# Sentinel owner for the board-edge keep-out. No net equals this string, so a
# cell carrying it is never free (see ``_Grid.free``).
_EDGE = "\x00EDGE"

# Half-width of the widest track the router can emit (32 mil power), in mil.
# Pad keep-outs are sized for this width so that any net can pass a foreign pad
# legally, independent of which net owns the pad or the route.
MAX_ROUTE_HALF = 32.0 / 2.0


def _halo(width: float, clearance: float, step: int) -> int:
    """Chebyshev halo (in cells) needed for a shape of ``width``."""
    return max(1, ceil((width / 2.0 + clearance) / step))


class _Grid:
    def __init__(self, x0, y0, x1, y1, step=10, edge_keepout=0):
        self.step = step
        self.x0, self.y0 = x0, y0
        self.nx = int((x1 - x0) // step) + 1
        self.ny = int((y1 - y0) // step) + 1
        self.edge_keepout = edge_keepout
        self.owner = {1: [[set() for _ in range(self.ny)] for _ in range(self.nx)],
                      2: [[set() for _ in range(self.ny)] for _ in range(self.nx)]}
        # Actual copper (track/via cells). Halos only live in ``owner`` so a
        # forward check can test a net's keep-out against copper, not against
        # another net's keep-out (which would double-count clearance).
        self.copper = {1: [[set() for _ in range(self.ny)] for _ in range(self.nx)],
                       2: [[set() for _ in range(self.ny)] for _ in range(self.nx)]}
        # Pad keep-outs are a set of *pad nets* per cell, independent of the
        # routing ``owner`` map. A set (not first-writer-wins) is required so
        # that overlapping keep-outs of different nets are all recorded: a wide
        # track of the first net must still stay out of the second pad.
        self.pad_block = {1: [[set() for _ in range(self.ny)] for _ in range(self.nx)],
                          2: [[set() for _ in range(self.ny)] for _ in range(self.nx)]}
        self._mark_edge_keepout(edge_keepout)

    def _mark_edge_keepout(self, k):
        if k <= 0:
            return
        for layer in (1, 2):
            for ix in range(self.nx):
                for iy in range(self.ny):
                    if ix < k or ix >= self.nx - k or iy < k or iy >= self.ny - k:
                        self.owner[layer][ix][iy].add(_EDGE)

    def reset(self):
        for layer in (1, 2):
            for ix in range(self.nx):
                for iy in range(self.ny):
                    self.owner[layer][ix][iy] = set()
                    self.copper[layer][ix][iy] = set()
                    self.pad_block[layer][ix][iy] = set()
        self._mark_edge_keepout(self.edge_keepout)

    def xy(self, ix, iy):
        return self.x0 + ix * self.step, self.y0 + iy * self.step

    def idx(self, x, y):
        return int(round((x - self.x0) / self.step)), int(round((y - self.y0) / self.step))

    def inb(self, ix, iy):
        return 0 <= ix < self.nx and 0 <= iy < self.ny

    def free(self, ix, iy, layer, net):
        if not self.inb(ix, iy):
            return False
        # A pad keep-out is usable only for the pad's own net. Any other pad
        # net covering the cell (including GND, which is never routed) blocks
        # it. This is what stops a wide track from using the overlap of two
        # different-net pad keep-outs.
        if any(m != net for m in self.pad_block[layer][ix][iy]):
            return False
        s = self.owner[layer][ix][iy]
        # Strict: a cell is usable only when it is empty or owned solely by
        # this net. Cells shared with any other net (or the edge) are blocked.
        return not s or s == {net}

    def claim(self, ix, iy, layer, net):
        # Reserve an empty cell for ``net``. Never take over a cell already
        # owned by another net (or the edge): a halo is a keep-out, not a
        # second owner, and shared cells would be unusable by either net.
        if not self.inb(ix, iy):
            return
        cell = self.owner[layer][ix][iy]
        if not cell:
            cell.add(net)

    def claim_halo(self, ix, iy, layer, net, halo):
        for dx in range(-halo, halo + 1):
            for dy in range(-halo, halo + 1):
                self.claim(ix + dx, iy + dy, layer, net)

    def claim_copper(self, ix, iy, layer, net):
        if self.inb(ix, iy):
            self.copper[layer][ix][iy].add(net)

    def copper_clear(self, ix, iy, layer, net, halo):
        """True when no other net's copper or pad keep-out lies in the halo."""
        for dx in range(-halo, halo + 1):
            for dy in range(-halo, halo + 1):
                jx, jy = ix + dx, iy + dy
                if not self.inb(jx, jy):
                    return False
                # A via/track halo may not reach into a foreign pad keep-out,
                # even when the centreline itself is still outside it.
                if any(m != net for m in self.pad_block[layer][jx][jy]):
                    return False
                c = self.copper[layer][jx][jy]
                if c and c != {net}:
                    return False
        return True

    def mark_pad_rect(self, x0, y0, x1, y1, net, layers=(1, 2)):
        """Record ``net``'s pad keep-out; never drops another net's entry."""
        # Cover every cell whose centre lies inside the rectangle.
        i0 = ceil((min(x0, x1) - self.x0) / self.step - 1e-9)
        i1 = floor((max(x0, x1) - self.x0) / self.step + 1e-9)
        j0 = ceil((min(y0, y1) - self.y0) / self.step - 1e-9)
        j1 = floor((max(y0, y1) - self.y0) / self.step + 1e-9)
        for ix in range(i0, i1 + 1):
            for iy in range(j0, j1 + 1):
                if not self.inb(ix, iy):
                    continue
                for layer in layers:
                    self.pad_block[layer][ix][iy].add(net)


def _width(net: str) -> float:
    return 32.0 if net in ("+5V", "VBUS", "VCC", "SYS", "BATT") else 10.0


def _pad_layer(pad: PadInfo) -> int:
    return pad.layer if pad.layer in (1, 2) else 1


def _astar(grid: _Grid, net: str, start, start_layer, goals,
           track_halo, via_halo):
    """Dijkstra over ``(ix, iy, layer, dir)``; goals are layer-aware cells.

    Two checks enforce clearance without double-counting: ``free`` keeps this
    net's centreline out of other nets' reserved halos, while ``copper_clear``
    keeps this net's halo off other nets' committed copper.
    """
    dirs = ((1, 0), (0, 1), (-1, 0), (0, -1))
    sx, sy = start
    st0 = (sx, sy, start_layer, 4)
    heap = [(0, st0)]
    dist = {st0: 0}
    came = {}
    while heap:
        cost, st = heapq.heappop(heap)
        if cost > dist.get(st, 1e18):
            continue
        x, y, layer, d = st
        # Layer-aware: a tree cell on the other layer is not a connection.
        if (x, y, layer) in goals:
            path = [(x, y, layer)]
            while st in came:
                st = came[st]
                path.append((st[0], st[1], st[2]))
            return list(reversed(path))
        for nd, (dx, dy) in enumerate(dirs):
            nx, ny = x + dx, y + dy
            if not grid.free(nx, ny, layer, net):
                continue
            if not grid.copper_clear(nx, ny, layer, net, track_halo):
                continue
            step_cost = 1 + (0 if d in (4, nd) else 1)
            ns = (nx, ny, layer, nd)
            nc = cost + step_cost
            if nc < dist.get(ns, 1e18):
                dist[ns] = nc
                came[ns] = st
                heapq.heappush(heap, (nc, ns))
        nl = 3 - layer
        # A via punches through both layers: its centred cell must be free on
        # both layers and its copper keep-out must clear both layers' copper.
        if (grid.free(x, y, nl, net)
                and grid.copper_clear(x, y, layer, net, via_halo)
                and grid.copper_clear(x, y, nl, net, via_halo)):
            ns = (x, y, nl, 4)
            nc = cost + 20
            if nc < dist.get(ns, 1e18):
                dist[ns] = nc
                came[ns] = st
                heapq.heappush(heap, (nc, ns))
    return None


def _path_geometry(grid, path, net, width, clearance):
    tracks: list[Track] = []
    vias: list[Via] = []
    if not path:
        return tracks, vias
    track_halo = _halo(width, clearance, grid.step)
    # A via must clear the widest copper it can meet (24 mil via or 32 mil net).
    via_halo = _halo(max(24.0, 32.0), clearance, grid.step)
    # Every track cell is copper and reserves its clearance halo on its layer.
    for x, y, layer in path:
        grid.claim_copper(x, y, layer, net)
        grid.claim_halo(x, y, layer, net, track_halo)
    run_start = path[0]
    prev = path[0]
    for cur in path[1:]:
        if cur[2] != prev[2]:
            if prev != run_start:
                tracks.extend(_segments(grid, run_start, prev, net, width))
            # Via at ``cur`` (same xy as ``prev``): copper on both layers plus
            # a via-sized keep-out on both layers.
            grid.claim_copper(cur[0], cur[1], 1, net)
            grid.claim_copper(cur[0], cur[1], 2, net)
            grid.claim_halo(cur[0], cur[1], 1, net, via_halo)
            grid.claim_halo(cur[0], cur[1], 2, net, via_halo)
            x, y = grid.xy(cur[0], cur[1])
            vias.append(Via(net, x, y))
            run_start = cur
        elif (cur[0] - prev[0], cur[1] - prev[1]) != (prev[0] - run_start[0],
                                                       prev[1] - run_start[1]):
            # direction change: emit the completed run
            if prev != run_start:
                tracks.extend(_segments(grid, run_start, prev, net, width))
            run_start = prev
        prev = cur
    if prev != run_start:
        tracks.extend(_segments(grid, run_start, prev, net, width))
    return tracks, vias


def _segments(grid, a, b, net, width):
    x1, y1 = grid.xy(a[0], a[1])
    x2, y2 = grid.xy(b[0], b[1])
    if x1 == x2 and y1 == y2:
        return []
    return [Track(net, a[2], x1, y1, x2, y2, width)]


def _route_one(grid, net, pads, clearance):
    width = _width(net)
    track_halo = _halo(width, clearance, grid.step)
    via_halo = _halo(max(24.0, 32.0), clearance, grid.step)
    tracks: list[Track] = []
    vias: list[Via] = []
    first = pads[0]
    first_layer = _pad_layer(first)
    ix, iy = grid.idx(first.x, first.y)
    # Seed at the pad centre when it is usable; otherwise try its 8 neighbours
    # and start at the first free one. Never seed on a foreign pad cell: a
    # keep-out overlap must not let this net start inside another net's pad.
    seed = None
    if grid.free(ix, iy, first_layer, net):
        seed = (ix, iy, first_layer)
    else:
        for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1),
                       (-1, 0), (-1, -1), (0, -1), (1, -1)):
            nx, ny = ix + dx, iy + dy
            if grid.free(nx, ny, first_layer, net):
                seed = (nx, ny, first_layer)
                break
    if seed is None:
        return None
    tree: set[tuple[int, int, int]] = {seed}
    grid.claim(seed[0], seed[1], seed[2], net)
    grid.claim_copper(seed[0], seed[1], seed[2], net)
    for pad in pads[1:]:
        layer = _pad_layer(pad)
        gx, gy = grid.idx(pad.x, pad.y)
        # A pad blocked by another net: try its 4 neighbours on the same layer.
        starts = [(gx, gy, layer)]
        if not grid.free(gx, gy, layer, net):
            starts = [(gx + dx, gy + dy, layer) for dx, dy in
                      ((1, 0), (-1, 0), (0, 1), (0, -1))]
        path = None
        for sx, sy, sl in starts:
            if not grid.inb(sx, sy) or not grid.free(sx, sy, sl, net):
                continue
            if not grid.copper_clear(sx, sy, sl, net, track_halo):
                continue
            path = _astar(grid, net, (sx, sy), sl, tree, track_halo, via_halo)
            if path:
                break
        if path is None:
            return None
        t, v = _path_geometry(grid, path, net, width, clearance)
        tracks.extend(t)
        vias.extend(v)
        tree.update((x, y, layer_) for x, y, layer_ in path)
    return tracks, vias


def _mark_pads(grid, pads, clearance, max_route_half=MAX_ROUTE_HALF):
    # Pad keep-outs live in their own per-cell set of pad nets, so overlapping
    # keep-outs of different nets are all preserved. GND is included: it is a
    # copper obstacle even though GND itself is never routed.
    for p in pads:
        if not p.net:
            continue
        # Expand for the widest routing net, not this pad's own net width: any
        # foreign track may pass here and needs clearance + its half-width.
        hx = p.w / 2.0 + clearance + max_route_half
        hy = p.h / 2.0 + clearance + max_route_half
        layers = (p.layer,) if p.layer in (1, 2) else (1, 2)
        grid.mark_pad_rect(p.x - hx, p.y - hy, p.x + hx, p.y + hy, p.net, layers)


def route(board_doc: dict, pads: list[PadInfo], netlist: dict,
          step: int = 10, clearance: float = 6.0,
          max_route_half: float = MAX_ROUTE_HALF) -> RouteResult:
    outline = board_doc["board"]["outline"]
    w = mm_to_mil(outline["width_mm"])
    h = mm_to_mil(outline["height_mm"])
    # Keep copper at least (widest track / 2 + clearance) off the outline.
    edge_keepout = _halo(32.0, clearance, step)
    grid = _Grid(-w / 2, -h / 2, w / 2, h / 2, step=step,
                 edge_keepout=edge_keepout)

    by_net: dict[str, list[PadInfo]] = {}
    for p in pads:
        if p.net and p.net != "GND":
            by_net.setdefault(p.net, []).append(p)

    netlist = netlist or {}
    nets = {n: ps for n, ps in by_net.items() if len(ps) >= 2}
    # Report netlist nets that cannot be routed instead of silently dropping.
    missing = sorted(n for n in netlist
                     if n and n != "GND" and len(by_net.get(n, [])) < 2)
    if not nets:
        return RouteResult(unrouted=missing)

    orders = [
        sorted(nets, key=lambda n: (-_width(n), len(nets[n]), n)),
        sorted(nets, key=lambda n: (len(nets[n]), -_width(n), n)),
        sorted(nets, reverse=True),
    ]
    best: RouteResult | None = None
    for order in orders:
        grid.reset()
        _mark_pads(grid, pads, clearance, max_route_half)
        tracks, vias, failed = [], [], []
        for net in order:
            ps = sorted(nets[net], key=lambda p: (p.x, p.y, p.pin))
            got = _route_one(grid, net, ps, clearance)
            if got is None:
                failed.append(net)
            else:
                tracks.extend(got[0])
                vias.extend(got[1])
        unrouted = sorted(set(failed) | set(missing))
        res = RouteResult(tracks=tracks, vias=vias, unrouted=unrouted)
        if best is None or len(res.unrouted) < len(best.unrouted):
            best = res
        if not res.unrouted:
            return res
    return best or RouteResult(unrouted=sorted(set(nets) | set(missing)))
