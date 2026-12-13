import json
import os
import shutil
from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.planner.rules_fallback import plan
from hwagent.schgen.layout import layout_schematic
from hwagent.schgen.emit import emit_js

ROOT = Path(__file__).resolve().parents[1]


class FakeParts:
    def __init__(self):
        self.parts = {
            "C7707": {"lcsc": "C7707", "mpn": "TLC555QDRG4",
                      "library_uuid": "LIB", "symbol_name": "TLC555QDRG4",
                      "symbol_uuid": "S1", "footprint_name": "SOIC-8",
                      "footprint_uuid": "F1", "device_uuid": "D1"},
        }

    def __getitem__(self, k):
        return self.parts[k]


def test_layout_is_deterministic():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    board = {"instances": design.instances, "nets": design.nets}
    runtime = FakeParts()
    a = layout_schematic(board, runtime)
    b = layout_schematic(board, runtime)
    assert a == b
    assert len(a["parts"]) == len(design.instances)
    assert {p["designator"] for p in a["parts"]} == set(design.instances)
    assert a["nets"] == design.nets


def test_emit_contains_parts_and_nets():
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    # layout only reads parts used by this board; fake the rest with a generic record
    class AnyParts:
        def __getitem__(self, k):
            return {"lcsc": k, "mpn": "X", "library_uuid": "LIB",
                    "symbol_name": "X", "symbol_uuid": "S", "footprint_name": "0805",
                    "footprint_uuid": "F", "device_uuid": "D"}
    job = layout_schematic({"instances": design.instances, "nets": design.nets},
                           AnyParts())
    js = emit_js(job)
    assert "sch_SourcePrimitiveComponent.add" in js
    assert "sch_SourcePrimitiveWire.add" in js
    assert "GND" in js and "CAP" in js
    assert '"designator": "U1"' in js or "'designator': 'U1'" in js


def test_layout_consumes_runtime_part_for_lcsc():
    board = {"instances": {"U9": {"kind": "ic", "value": "IGNORED",
                                  "lcsc": "C7707"}},
             "nets": {}}
    job = layout_schematic(board, FakeParts())
    part = job["parts"][0]
    assert part["lcsc"] == "C7707"
    assert part["libraryUuid"] == "LIB"
    assert part["symbolName"] == "TLC555QDRG4"


def test_layout_fails_closed_when_lcsc_has_no_runtime_part():
    from hwagent.eda.base import EdaError

    board = {"instances": {"U9": {"kind": "ic", "lcsc": "C_MISSING"}},
             "nets": {}}
    with pytest.raises(EdaError):
        layout_schematic(board, FakeParts())


def test_format_gate_non_dict_fails_closed():
    from hwagent.schgen.writer import _format_failed

    assert _format_failed(None) is True
    assert _format_failed(["ok"]) is True
    assert _format_failed("ok") is True
    assert _format_failed({"ok": True, "errors": []}) is False


def test_layout_fails_closed_over_16_slots():
    from hwagent.eda.base import EdaError

    class AnyParts:
        def __getitem__(self, k):
            return {"lcsc": k, "mpn": "X", "library_uuid": "LIB",
                    "symbol_name": "X"}

    instances = {f"R{i}": {"kind": "resistor", "lcsc": "C1"}
                 for i in range(17)}
    with pytest.raises(EdaError, match="槽位"):
        layout_schematic({"instances": instances, "nets": {}}, AnyParts())


def test_unconnected_pin_is_not_masked_as_nc():
    # A pin that is neither in a net nor in nc_pins must not be added to the
    # applied NC set; the emitter reports it as an error instead.
    class AnyParts:
        def __getitem__(self, k):
            return {"lcsc": k, "mpn": "X", "library_uuid": "LIB",
                    "symbol_name": "X", "symbol_uuid": "S", "footprint_name": "0805",
                    "footprint_uuid": "F", "device_uuid": "D"}

    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    # U1.3 exists on the symbol but is deliberately left out of both nets and
    # nc_pins, so it is the "neither netted nor NC" case.
    nc = [m for m in design.nc_pins if m != "U1.3"]
    board = {"instances": design.instances, "nets": design.nets,
             "nc_pins": nc}
    job = layout_schematic(board, AnyParts())
    assert "U1.3" not in {m for members in job["nets"].values() for m in members}
    assert "U1.3" not in job["nc"]
    js = emit_js(job)
    assert json.dumps(nc) in js
    assert "ncSet.add(member)" not in js
    assert "'unconnected ' + member" in js


@pytest.mark.skipif(shutil.which("lceda-pro") is None
                    or os.environ.get("HWAGENT_EDA") == "0",
                    reason="嘉立创EDA CLI 未安装或 HWAGENT_EDA=0")
def test_write_schematic_live(tmp_path):
    from hwagent.eda.lceda import LcedaAdapter
    from hwagent.eda.parts import resolve_parts
    from hwagent.eda.project import scaffold
    from hwagent.parts.catalog import Catalog

    adapter = LcedaAdapter()
    eda = scaffold(adapter, tmp_path, "hwagent-sch-live")
    try:
        spec = plan("555 呼吸灯")
        design = build_circuit("ne555_blinker_v1", spec)
        # The circuit template holds catalog keys, not LCSC ids. The live
        # resolver needs the LCSC ids, so join through the catalog here.
        catalog = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")
        lcsc_by_ref = {p.ref: catalog.get(p.key)["lcsc"] for p in design.parts}
        board = {"instances": {ref: {**inst, "lcsc": lcsc_by_ref[ref]}
                               for ref, inst in design.instances.items()},
                 "nets": design.nets,
                 "nc_pins": design.nc_pins}
        runtime = resolve_parts(adapter, eda.session,
                                [i["lcsc"] for i in board["instances"].values()])
        out = __import__("hwagent.schgen.writer", fromlist=["write_schematic"]).write_schematic(
            adapter, eda, board, runtime)
        assert out["erc"] is True
        assert out["stubs"] > 0
    finally:
        eda.close(adapter)
