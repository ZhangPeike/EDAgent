import copy
import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.errors import DesignError
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.emit import emit_place_js, pad_geometry
from hwagent.pcbgen.placer import place
from hwagent.pcbgen.writer import _format_failed
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _job():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    board = built.board_doc
    placements = place(board, CAT)
    runtime = {inst["lcsc"]: {"library_uuid": "LIB", "device_uuid": "DEV-"+ref}
               for ref, inst in board["instances"].items()}
    return board, placements, runtime


def test_emit_place_js_contains_outline_and_pads():
    board, placements, runtime = _job()
    js = emit_place_js(board, placements, runtime)
    assert "pcb_PrimitivePolyline.create" in js
    assert "pcb_PrimitiveComponent.create" in js
    assert "pcb_PrimitivePad.modify" in js
    assert "getState_Pad" in js
    assert "GND" in js and "CAP" in js


def test_emit_uses_placement_layer():
    board, placements, runtime = _job()
    placements["U1"] = replace(placements["U1"], layer=2)
    js = emit_place_js(board, placements, runtime)
    assert '"layer": 2' in js


def test_emit_circle_without_diameter_raises():
    board, placements, runtime = _job()
    board = copy.deepcopy(board)
    board["board"]["outline"] = {"shape": "circle", "radius_mm": 22.5}
    with pytest.raises(DesignError):
        emit_place_js(board, placements, runtime)


@pytest.mark.parametrize("shape,expected", [
    (["RECT", 11.8, 51.2, 0], (11.8, 51.2)),
    (["ELLIPSE", 20, 30], (20.0, 30.0)),
    (["OVAL", 23.2, 70.9], (23.2, 70.9)),
    (["NGON", 60, 6], (60.0, 60.0)),
])
def test_pad_geometry_axis_shapes(shape, expected):
    assert pad_geometry(shape) == pytest.approx(expected)


def test_pad_geometry_polygon_bounding_box():
    flat = ["POLYGON", [0, 0, 10, 0, 10, 20, 0, 20]]
    pairs = ["POLYGON", [[0, 0], [10, 0], [10, 20], [0, 20]]]
    # Shape captured from a live J1.A1B12 pad: segment list with "L" commands.
    segments = ["POLYGON", [-509.692, 71.812, "L", -521.502, 71.812,
                            -533.313, 71.8, -533.313, 123.0,
                            -509.692, 123.0]]
    assert pad_geometry(flat) == pytest.approx((10.0, 20.0))
    assert pad_geometry(pairs) == pytest.approx((10.0, 20.0))
    assert pad_geometry(segments) == pytest.approx((23.621, 51.2))


@pytest.mark.parametrize("shape", [
    None, [], ["TRIANGLE", 1, 2], ["RECT", 1, None],
    ["NGON", 0, 6], ["NGON", 60, 2], ["NGON", 60],
    ["POLYGON"], ["POLYGON", ["L"]], ["POLYGON", [0, 0, 10, 0, 10]],
    ["POLYGON", [0, 0, 0, 20]],
])
def test_pad_geometry_unknown_or_degenerate_returns_none(shape):
    assert pad_geometry(shape) is None


def test_format_gate_ok_false_fails():
    assert _format_failed({"ok": False}) is True


@pytest.mark.parametrize("record_type", ["POLY", "PAD", "COMPONENT"])
def test_format_gate_schema_required_design_record_fails(record_type):
    v = {"ok": False, "problems": [{
        "severity": "error", "code": "SCHEMA_REQUIRED", "type": record_type}]}
    assert _format_failed(v) is True


def test_format_gate_editor_chrome_errors_pass():
    v = {"ok": False, "problems": [
        {"severity": "error", "code": "SCHEMA_REQUIRED", "type": "PREFERENCE"},
        {"severity": "error", "code": "SCHEMA_REQUIRED", "type": "PRIMITIVE"},
    ]}
    assert _format_failed(v) is False


def test_format_gate_chrome_with_matching_summary_passes():
    # Mirrors the live editor: summary counts the chrome problems, plus info.
    v = {"ok": False, "summary": {"error": 2, "info": 1}, "problems": [
        {"severity": "error", "code": "SCHEMA_REQUIRED", "type": "PREFERENCE"},
        {"severity": "error", "code": "SCHEMA_REQUIRED", "type": "PRIMITIVE"},
        {"severity": "info", "code": "REF_UNVERIFIABLE", "type": "META"},
    ]}
    assert _format_failed(v) is False


def test_format_gate_hidden_summary_error_fails():
    v = {"ok": True, "summary": {"error": 2}, "problems": [
        {"severity": "error", "code": "SCHEMA_REQUIRED", "type": "PREFERENCE"},
    ]}
    assert _format_failed(v) is True


def test_format_gate_non_dict_fails_closed():
    assert _format_failed(None) is True
    assert _format_failed(["ok"]) is True
    assert _format_failed("ok") is True


def test_format_gate_top_level_errors_even_with_problems():
    problems = [{"severity": "warning", "code": "SOMETHING"}]
    assert _format_failed({"ok": True, "errors": ["boom"],
                           "problems": problems}) is True
    assert _format_failed({"ok": True, "summary": {"error": 3},
                           "problems": problems}) is True


@pytest.mark.skipif(shutil.which("lceda-pro") is None
                    or os.environ.get("HWAGENT_EDA") == "0",
                    reason="嘉立创EDA CLI 未安装或 HWAGENT_EDA=0")
def test_write_pcb_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    from hwagent.eda.parts import resolve_parts
    from hwagent.eda.project import scaffold
    from hwagent.pcbgen.writer import write_pcb

    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    adapter = LcedaAdapter()
    eda = scaffold(adapter, tmp_path, "hwagent-pcb-live")
    try:
        runtime = resolve_parts(adapter, eda.session,
                                [i["lcsc"] for i in built.board_doc["instances"].values()])
        placements = place(built.board_doc, CAT)
        out = write_pcb(adapter, eda, built.board_doc, placements, runtime)
        expected = len(built.board_doc["instances"])
        assert out["components"] == expected
        assert out["total_components"] == expected
        assert not out["errors"]

        expected_nets = set(built.board_doc["nets"])
        assert len(expected_nets) == 10
        assert set(out["nets"]) == expected_nets
        assert len(out["pads"]) == 42

        pads = {(p["ref"], p["pin"]): p for p in out["pads"]}
        for net, members in built.board_doc["nets"].items():
            for member in members:
                ref, pin = member.split(".", 1)
                assert pads[(ref, pin)]["net"] == net

        # Real pad geometry, never the old 40x40 mil default.
        assert all(p["w"] > 0 and p["h"] > 0 for p in out["pads"])
        assert all((p["w"], p["h"]) != (40.0, 40.0) for p in out["pads"])
        a5 = pads[("J1", "A5")]
        assert a5["w"] == pytest.approx(11.8)
        assert a5["h"] == pytest.approx(51.2)
        a1b12 = pads[("J1", "A1B12")]
        assert 20 < a1b12["w"] < 30
        assert 45 < a1b12["h"] < 60
    finally:
        eda.close(adapter)
