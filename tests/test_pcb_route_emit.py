import json
import os
import re
import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.eda.base import EdaError
from hwagent.errors import DesignError
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.emit import (emit_editor_autoroute_js, emit_routes_js,
                                 _outline_job)
from hwagent.pcbgen.router import Track, Via, RouteResult
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _board():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    return build_netlist(spec, design, sel, CAT).board_doc


def _usb_pads():
    """Minimal USB-C pad map so the fallback keepout gate has geometry."""
    return [
        {"ref": "J1", "pin": "1", "x": -530.8, "y": 97.4,
         "w": 23.62, "h": 51.18, "net": "GND"},
        {"ref": "J1", "pin": "2", "x": -190.3, "y": -97.4,
         "w": 23.62, "h": 51.18, "net": "+5V"},
    ]


def _job(js: str) -> dict:
    match = re.search(r"const JOB = (\{.*?\});\s*\n", js, re.S)
    assert match, "emit_routes_js did not embed a JOB payload"
    return json.loads(match.group(1))


def test_emit_routes_js():
    board = _board()
    r = RouteResult(tracks=[Track("CAP", 1, 0, 0, 100, 0, 10)],
                    vias=[Via("CAP", 100, 0)])
    js = emit_routes_js(r, board)
    assert "pcb_PrimitiveLine.create" in js
    assert "pcb_PrimitiveVia.create" in js
    assert "pcb_PrimitivePour.create" in js


def test_emit_routes_js_payload_contains_every_track_and_via():
    """Offline coverage of the own-route emission branch: the job JSON must
    carry every router track/via with all fields the template reads."""
    board = _board()
    r = RouteResult(
        tracks=[Track("CAP", 1, 0.0, 0.0, 100.0, 0.0, 10.0),
                Track("LED_K", 2, 100.0, 0.0, 100.0, 50.0, 10.0)],
        vias=[Via("CAP", 100.0, 0.0),
              Via("LED_K", 100.0, 50.0, hole=14.0, diameter=28.0)])
    job = _job(emit_routes_js(r, board))
    assert job["pour"] is True
    assert job["outline"]["shape"] == "rect"
    assert job["tracks"] == [
        {"net": "CAP", "layer": 1, "x1": 0.0, "y1": 0.0,
         "x2": 100.0, "y2": 0.0, "width": 10.0},
        {"net": "LED_K", "layer": 2, "x1": 100.0, "y1": 0.0,
         "x2": 100.0, "y2": 50.0, "width": 10.0},
    ]
    assert job["vias"] == [
        {"net": "CAP", "x": 100.0, "y": 0.0, "hole": 12, "diameter": 24},
        {"net": "LED_K", "x": 100.0, "y": 50.0, "hole": 14.0, "diameter": 28.0},
    ]


def test_circle_outline_requires_diameter():
    board = {"board": {"outline": {"shape": "circle"}}}
    with pytest.raises(DesignError):
        _outline_job(board)
    board["board"]["outline"]["diameter_mm"] = 0
    with pytest.raises(DesignError):
        _outline_job(board)


def test_emit_editor_autoroute_js():
    board = _board()
    js = emit_editor_autoroute_js(board)
    assert "startAutoRouting" in js
    assert "getRatlines" in js


def test_autoroute_classes_put_gnd_in_pwr():
    """GND must be a PWR-class member (32 mil) but still skipped by the router."""
    board = _board()
    js = emit_editor_autoroute_js(board)
    job = _job(js)
    classes = {c["name"]: c for c in job["classes"]}
    assert "GND" in classes["PWR"]["nets"]
    assert "GND" not in classes["SIG"]["nets"]
    assert classes["PWR"]["width"] == 32
    present = [n for n in ("+5V", "VBUS", "VCC", "SYS", "BATT")
               if n in board["nets"]]
    for net in present:
        assert net in classes["PWR"]["nets"]
    # The editor routes GND with the PWR class; only the Python router skips it.
    assert "skipNets" not in js


def test_autoroute_emits_nowires_keepouts():
    board = _board()
    js = emit_editor_autoroute_js(
        board, [{"ref": "J1", "x0": -525.8, "x1": -195.3,
                 "y0": -85.4, "y1": 85.4}])
    job = _job(js)
    assert job["keepouts"] == [{"ref": "J1", "x0": -525.8, "x1": -195.3,
                                "y0": -85.4, "y1": 85.4}]
    assert "pcb_PrimitiveRegion.create" in js
    assert "[5], 'HWAGENT-NOWIRES-'" in js
    assert "pcb_PrimitiveRegion.getAll" in js   # stale regions are cleared


def test_usb_keepouts_computed_from_returned_pads():
    from hwagent.pcbgen.writer import _usb_keepouts

    board = {"instances": {"J1": {"package": "USB-C-SMD"},
                           "U1": {"package": "SOIC-8"}}}
    pads = [
        {"ref": "J1", "x": -530.8, "y": 97.4},
        {"ref": "J1", "x": -190.3, "y": 97.4},
        {"ref": "J1", "x": -530.8, "y": -97.4},
        {"ref": "J1", "x": -190.3, "y": -97.4},
        {"ref": "U1", "x": 0, "y": 0},
    ]
    out = _usb_keepouts(board, pads)
    assert len(out) == 1
    assert out[0]["ref"] == "J1"
    assert out[0]["x0"] == pytest.approx(-525.8)
    assert out[0]["x1"] == pytest.approx(-195.3)
    assert out[0]["y0"] == pytest.approx(-85.4)
    assert out[0]["y1"] == pytest.approx(85.4)
    # Non-USB parts never produce a keepout, even without a USB instance.
    assert _usb_keepouts({"instances": {"U1": {"package": "SOIC-8"}}}, pads) == []


def test_usb_keepouts_fail_closed_when_usb_ref_has_no_pads():
    from hwagent.eda.base import EdaError
    from hwagent.pcbgen.writer import _usb_keepouts

    board = {"instances": {"J1": {"package": "USB-C-SMD"}}}
    with pytest.raises(EdaError, match="USB"):
        _usb_keepouts(board, [])
    with pytest.raises(EdaError, match="USB"):
        _usb_keepouts(board, [{"ref": "U1", "x": 0, "y": 0}])


def test_usb_gap_keepouts_block_narrow_inter_pad_gaps():
    """A 7.9 mil shell/VBUS gap is narrower than any track + clearance."""
    from hwagent.pcbgen.writer import _usb_gap_keepouts

    board = {"instances": {"J1": {"package": "USB-C-SMD"}}}
    # Real USB-C shell pad (A1B12) right edge -671.57 and VBUS (A4B9) left
    # edge -663.70: a 7.87 mil GND-to-signal gap on the y=97.4 row. The next
    # pads (CC1, USB_DP) are non-GND: RECT pads are modeled correctly, so
    # their narrow gaps must stay routable (otherwise CC1/CC2 strand).
    pads = [
        {"ref": "J1", "x": -683.4, "y": 97.4, "w": 23.62, "h": 51.18,
         "net": "GND"},
        {"ref": "J1", "x": -651.9, "y": 97.4, "w": 23.62, "h": 51.18,
         "net": "+5V"},
        {"ref": "J1", "x": -606.6, "y": 97.4, "w": 23.62, "h": 51.18,
         "net": "CC1"},
        {"ref": "J1", "x": -567.2, "y": 97.4, "w": 23.62, "h": 51.18,
         "net": "USB_DP"},
    ]
    out = _usb_gap_keepouts(board, pads)
    assert len(out) == 1
    gap = out[0]
    assert gap["ref"] == "J1"
    assert gap["inset"] == 0
    assert gap["x0"] == pytest.approx(-671.59, abs=1e-6)
    assert gap["x1"] == pytest.approx(-663.71, abs=1e-6)
    assert gap["y0"] == pytest.approx(71.81, abs=1e-6)
    assert gap["y1"] == pytest.approx(122.99, abs=1e-6)


def test_autoroute_keepout_template_honors_exact_inset():
    """Body keepouts default to the 13 mil inset; gap keepouts pass inset 0."""
    board = _board()
    js = emit_editor_autoroute_js(
        board, [{"ref": "J1", "x0": -525.8, "x1": -195.3,
                 "y0": -85.4, "y1": 85.4}])
    assert "k.inset === undefined" in js
    assert "? 13 : Number(k.inset)" in js


def test_no_gnd_via_in_pad_remains():
    """GND connectivity comes from pours, never from via-in-pad primitives."""
    import hwagent.pcbgen.emit as emit

    assert not hasattr(emit, "GND_PAD_VIAS")
    board = _board()
    own = emit_routes_js(
        RouteResult(tracks=[Track("CAP", 1, 0, 0, 10, 0, 10)]), board)
    auto = emit_editor_autoroute_js(board)
    for js in (own, auto):
        assert "pcb_PrimitiveVia.create('GND'" not in js
        assert "__GND_VIAS__" not in js


def test_route_and_emit_fallback_reports_leftover_rats(monkeypatch):
    """A fallback that still leaves ratlines must surface them in ``unrouted``."""
    from hwagent.pcbgen import writer as w

    board = _board()
    monkeypatch.setattr(
        w, "route",
        lambda *a, **k: RouteResult(
            tracks=[Track("CAP", 1, 0, 0, 10, 0, 10)],
            unrouted=["CAP"]))

    class FakeAdapter:
        def __init__(self):
            self.calls = []

        def invoke(self, session, js, timeout_ms=0):
            self.calls.append(js)
            return {"state": "completed", "error": None, "rats": ["CAP"]}

    class FakeEda:
        session = "s"

    adapter = FakeAdapter()
    out = w.route_and_emit(adapter, FakeEda(), board, _usb_pads(), {},
                           allow_editor_fallback=True)
    assert out["used_editor_fallback"] is True
    assert out["rats"] == ["CAP"]
    assert out["unrouted"] == ["CAP"]
    # Own-router geometry was never emitted (REMOVE fallback): final copper
    # counts are unknown, not the own-router counts.
    assert out["tracks"] == 0 and out["vias"] == 0
    assert out["own_tracks"] == 1 and out["own_vias"] == 0
    assert "startAutoRouting" in adapter.calls[0]


@pytest.mark.parametrize("reply", [
    {"state": "failed", "error": "precheck failed", "rats": []},
    {"state": "timeout", "error": None, "rats": []},
    {"state": "completed", "error": "pour failed", "rats": []},
    {},
])
def test_route_and_emit_raises_when_autoroute_does_not_complete(
        monkeypatch, reply):
    """A failed/timed-out/missing autoroute must not pass on ratlines."""
    from hwagent.pcbgen import writer as w

    board = _board()
    monkeypatch.setattr(w, "route",
                        lambda *a, **k: RouteResult(unrouted=["CAP"]))

    class FakeAdapter:
        def invoke(self, session, js, timeout_ms=0):
            return reply

    class FakeEda:
        session = "s"

    with pytest.raises(EdaError):
        w.route_and_emit(FakeAdapter(), FakeEda(), board, _usb_pads(), {},
                         allow_editor_fallback=True)


def test_route_and_emit_raises_on_own_route_emission_errors(monkeypatch):
    """Primitive create failures in the own-route branch must not be hidden."""
    from hwagent.pcbgen import writer as w

    board = _board()
    monkeypatch.setattr(
        w, "route",
        lambda *a, **k: RouteResult(
            tracks=[Track("CAP", 1, 0, 0, 10, 0, 10)]))

    class FakeAdapter:
        def invoke(self, session, js, timeout_ms=0):
            return {"tracks": 0, "vias": 0,
                    "errors": ["line CAP"], "rats": []}

    class FakeEda:
        session = "s"

    with pytest.raises(EdaError):
        w.route_and_emit(FakeAdapter(), FakeEda(), board, [], {},
                         allow_editor_fallback=False)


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
    assert out == {"tracks": 1, "vias": 0, "own_tracks": 1, "own_vias": 0,
                   "rats": [], "unrouted": [], "used_editor_fallback": False}


@pytest.mark.skipif(shutil.which("lceda-pro") is None
                    or os.environ.get("HWAGENT_EDA") == "0",
                    reason="嘉立创EDA CLI 未安装或 HWAGENT_EDA=0")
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
        # Own-router counts are always exposed separately; when the editor
        # fallback ran, the final tracks/vias were not counted by us.
        assert "own_tracks" in out and "own_vias" in out
        if out["used_editor_fallback"]:
            assert out["tracks"] == 0
            assert out["vias"] == 0
    finally:
        eda.close(adapter)
