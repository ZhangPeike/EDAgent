"""2-layer grid A* maze router.

- 10 mil grid, 6 mil clearance by default.
- GND is skipped (handled by pours); other nets get tracks.
- Each net is routed as a chain: each next pad connects to the existing tree.
- Rip-up/retry with three deterministic net orders; partial results are
  reported honestly via RouteResult.unrouted.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from math import ceil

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


class _Grid:
    def __init__(self, x0, y0, x1, y1, step=10):
        self.step = step
        self.x0, self.y0 = x0, y0
        self.nx = int((x1 - x0) // step) + 1
        self.ny = int((y1 - y0) // step) + 1
        self.owner = {1: [[set() for _ in range(self.ny)] for _ in range(self.nx)],
                      2: [[set() for _ in range(self.ny)] for _ in range(self.nx)]}

    def xy(self, ix, iy):
        return self.x0 + ix * self.step, self.y0 + iy * self.step

    def idx(self, x, y):
        return int(round((x - self.x0) / self.step)), int(round((y - self.y0) / self.step))

    def inb(self, ix, iy):
        return 0 <= ix < self.nx and 0 <= iy < self.ny

    def free(self, ix, iy, layer, net):
        if not self.inb(ix, iy):
            return False
        s = self.owner[layer][ix][iy]
        return not s or net in s

    def claim(self, ix, iy, layer, net):
        if self.inb(ix, iy):
            self.owner[layer][ix][iy].add(net)

    def mark_rect(self, x0, y0, x1, y1, net, layers=(1, 2)):
        i0, j0 = self.idx(x0, y0)
        i1, j1 = self.idx(x1, y1)
        for ix in range(min(i0, i1), max(i0, i1) + 1):
            for iy in range(min(j0, j1), max(j0, j1) + 1):
                for layer in layers:
                    self.claim(ix, iy, layer, net)


def _width(net: str) -> float:
    return 32.0 if net in ("+5V", "VBUS", "VCC", "SYS", "BATT") else 10.0


def _astar(grid: _Grid, net: str, start, goals):
    """Dijkstra over ``(ix, iy, layer, dir)``; goals are layer-aware cells."""
    dirs = ((1, 0), (0, 1), (-1, 0), (0, -1))
    sx, sy = start
    st0 = (sx, sy, 1, 4)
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
            step_cost = 1 + (0 if d in (4, nd) else 1)
            ns = (nx, ny, layer, nd)
            nc = cost + step_cost
            if nc < dist.get(ns, 1e18):
                dist[ns] = nc
                came[ns] = st
                heapq.heappush(heap, (nc, ns))
        nl = 3 - layer
        if grid.free(x, y, nl, net):
            ns = (x, y, nl, 4)
            nc = cost + 20
            if nc < dist.get(ns, 1e18):
                dist[ns] = nc
                came[ns] = st
                heapq.heappush(heap, (nc, ns))
    return None


def _path_geometry(grid, path, net, width):
    tracks: list[Track] = []
    vias: list[Via] = []
    if not path:
        return tracks, vias
    grid.claim(path[0][0], path[0][1], path[0][2], net)
    run_start = path[0]
    prev = path[0]
    for cur in path[1:]:
        grid.claim(cur[0], cur[1], cur[2], net)
        if cur[2] != prev[2]:
            if prev != run_start:
                tracks.extend(_segments(grid, run_start, prev, net, width))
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


def _route_one(grid, net, pads):
    width = _width(net)
    tree: set[tuple[int, int, int]] = set()
    tracks: list[Track] = []
    vias: list[Via] = []
    first = pads[0]
    ix, iy = grid.idx(first.x, first.y)
    tree.add((ix, iy, 1))
    grid.claim(ix, iy, 1, net)
    for pad in pads[1:]:
        goal = grid.idx(pad.x, pad.y)
        # A pad blocked by another net: try its 4 neighbours.
        starts = [goal]
        if not grid.free(goal[0], goal[1], 1, net):
            starts = [(goal[0] + dx, goal[1] + dy) for dx, dy in
                      ((1, 0), (-1, 0), (0, 1), (0, -1))]
        path = None
        for s in starts:
            if not grid.inb(*s) or not grid.free(s[0], s[1], 1, net):
                continue
            path = _astar(grid, net, s, tree)
            if path:
                break
        if path is None:
            return None
        t, v = _path_geometry(grid, path, net, width)
        tracks.extend(t)
        vias.extend(v)
        tree.update((x, y, _) for x, y, _ in path)
    return tracks, vias


def route(board_doc: dict, pads: list[PadInfo], netlist: dict,
          step: int = 10, clearance: float = 6.0) -> RouteResult:
    outline = board_doc["board"]["outline"]
    w = mm_to_mil(outline["width_mm"])
    h = mm_to_mil(outline["height_mm"])
    grid = _Grid(-w / 2, -h / 2, w / 2, h / 2, step=step)
    for p in pads:
        if not p.net or p.net == "GND":
            continue
        grid.mark_rect(p.x - p.w / 2 - clearance, p.y - p.h / 2 - clearance,
                       p.x + p.w / 2 + clearance, p.y + p.h / 2 + clearance,
                       p.net)
    by_net: dict[str, list[PadInfo]] = {}
    for p in pads:
        if p.net and p.net != "GND":
            by_net.setdefault(p.net, []).append(p)
    nets = {n: ps for n, ps in by_net.items() if len(ps) >= 2}
    if not nets:
        return RouteResult()

    orders = [
        sorted(nets, key=lambda n: (-_width(n), len(nets[n]), n)),
        sorted(nets, key=lambda n: (len(nets[n]), -_width(n), n)),
        sorted(nets, reverse=True),
    ]
    best: RouteResult | None = None
    for order in orders:
        # reset ownership to obstacles
        for layer in (1, 2):
            for ix in range(grid.nx):
                for iy in range(grid.ny):
                    grid.owner[layer][ix][iy] = set()
        for p in pads:
            if p.net and p.net != "GND":
                grid.mark_rect(p.x - p.w / 2 - clearance, p.y - p.h / 2 - clearance,
                               p.x + p.w / 2 + clearance, p.y + p.h / 2 + clearance,
                               p.net)
        tracks, vias, failed = [], [], []
        for net in order:
            ps = sorted(nets[net], key=lambda p: (p.x, p.y, p.pin))
            got = _route_one(grid, net, ps)
            if got is None:
                failed.append(net)
            else:
                tracks.extend(got[0])
                vias.extend(got[1])
        res = RouteResult(tracks=tracks, vias=vias, unrouted=sorted(failed))
        if best is None or len(res.unrouted) < len(best.unrouted):
            best = res
        if not res.unrouted:
            return res
    return best or RouteResult(unrouted=sorted(nets))
