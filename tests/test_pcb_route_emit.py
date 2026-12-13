import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.emit import emit_editor_autoroute_js, emit_routes_js
from hwagent.pcbgen.router import Track, Via, RouteResult
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _board():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    return build_netlist(spec, design, sel, CAT).board_doc


def test_emit_routes_js():
    board = _board()
    r = RouteResult(tracks=[Track("CAP", 1, 0, 0, 100, 0, 10)],
                    vias=[Via("CAP", 100, 0)])
    js = emit_routes_js(r, board)
    assert "pcb_PrimitiveLine.create" in js
    assert "pcb_PrimitiveVia.create" in js
    assert "pcb_PrimitivePour.create" in js


def test_emit_editor_autoroute_js():
    board = _board()
    js = emit_editor_autoroute_js(board)
    assert "startAutoRouting" in js
    assert "getRatlines" in js


def test_route_and_emit_fallback_reports_leftover_rats(monkeypatch):
    """A fallback that still leaves ratlines must surface them in ``unrouted``."""
    from hwagent.pcbgen import writer as w

    board = _board()
    monkeypatch.setattr(w, "route",
                        lambda *a, **k: RouteResult(unrouted=["CAP"]))

    class FakeAdapter:
        def __init__(self):
            self.calls = []

        def invoke(self, session, js, timeout_ms=0):
            self.calls.append(js)
            return {"rats": ["CAP"]}

    class FakeEda:
        session = "s"

    adapter = FakeAdapter()
    out = w.route_and_emit(adapter, FakeEda(), board, [], {},
                           allow_editor_fallback=True)
    assert out["used_editor_fallback"] is True
    assert out["rats"] == ["CAP"]
    assert out["unrouted"] == ["CAP"]
    assert "startAutoRouting" in adapter.calls[0]


def test_route_and_emit_accepts_netlist_doc(monkeypatch):
    """``route`` needs {net: members}; a full netlist_doc must be unwrapped."""
    from hwagent.pcbgen import writer as w

    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    seen = {}

    def fake_route(board_doc, pads, netlist, **kw):
        seen["netlist"] = netlist
        return RouteResult(tracks=[Track("CAP", 1, 0, 0, 10, 0, 10)])

    monkeypatch.setattr(w, "route", fake_route)

    class FakeAdapter:
        def invoke(self, session, js, timeout_ms=0):
            return {"rats": []}

    class FakeEda:
        session = "s"

    out = w.route_and_emit(FakeAdapter(), FakeEda(), built.board_doc, [],
                           built.netlist_doc, allow_editor_fallback=False)
    assert seen["netlist"] == built.board_doc["nets"]
    assert out == {"tracks": 1, "vias": 0, "rats": [],
                   "unrouted": [], "used_editor_fallback": False}


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
def test_route_and_emit_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    from hwagent.eda.parts import resolve_parts
    from hwagent.eda.project import scaffold
    from hwagent.pcbgen.placer import place
    from hwagent.pcbgen.writer import route_and_emit, write_pcb

    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    board = built.board_doc
    adapter = LcedaAdapter()
    eda = scaffold(adapter, tmp_path, "hwagent-route-live")
    try:
        runtime = resolve_parts(adapter, eda.session,
                                [i["lcsc"] for i in board["instances"].values()])
        placements = place(board, CAT)
        placed = write_pcb(adapter, eda, board, placements, runtime)
        out = route_and_emit(adapter, eda, board, placed["pads"], built.netlist_doc)
        assert out["rats"] == []
        assert out["unrouted"] == []
    finally:
        eda.close(adapter)
