import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.eda.base import mm_to_mil
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.emit import emit_place_js
from hwagent.pcbgen.placer import place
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
    assert "GND" in js and "CAP" in js


@pytest.mark.skipif(shutil.which("lceda-pro") is None,
                    reason="嘉立创EDA CLI 未安装")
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
        assert out["components"] == len(built.board_doc["instances"])
        assert out["pads"]
        assert not out["errors"]
    finally:
        eda.close(adapter)
