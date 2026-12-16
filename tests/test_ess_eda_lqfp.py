"""Task 12: LQFP-48 schematic/PCB support."""
from __future__ import annotations

from hwagent.pcbgen.sizes import package_size_mil
from hwagent.pcbgen.writer import _routing_profile
from hwagent.schgen.layout import layout_schematic


def _board_15():
    inst = {"U1": {"kind": "mcu", "value": "STM32F103C8T6", "lcsc": "C_MCU",
                   "package": "LQFP-48"}}
    kinds = ["crystal", "cap", "cap", "cap", "cap", "cap", "cap",
             "resistor", "resistor", "resistor", "led", "switch",
             "connector", "connector"]
    for i, kind in enumerate(kinds, start=1):
        inst[f"R{i}"] = {"kind": kind, "value": f"X{i}", "lcsc": f"C_{i}"}
    return {"instances": inst, "nets": {}, "nc_pins": []}


def _runtime(board):
    out = {}
    for ref, inst in board["instances"].items():
        out[inst["lcsc"]] = {"library_uuid": f"lib_{ref}",
                             "symbol_name": inst["value"],
                             "align_x": 0, "align_y": 0}
    return out


def test_mcu_takes_two_slots_and_all_15_fit():
    board = _board_15()
    job = layout_schematic(board, _runtime(board))
    assert len(job["parts"]) == 15
    u1 = next(p for p in job["parts"] if p["ref"] == "U1")
    assert u1["span"] == 2
    # no two placements share a slot: 15 parts fill exactly 16 slots
    coords = [(p["x"], p["y"]) for p in job["parts"]]
    assert len(set(coords)) == 15


def test_16_single_slot_parts_still_fit():
    board = {"instances": {f"R{i}": {"kind": "resistor", "value": f"R{i}",
                                     "lcsc": f"C{i}"} for i in range(16)},
             "nets": {}, "nc_pins": []}
    job = layout_schematic(board, _runtime(board))
    assert len(job["parts"]) == 16


def test_17_parts_raise():
    from hwagent.eda.base import EdaError
    board = {"instances": {f"R{i}": {"kind": "resistor", "value": f"R{i}",
                                     "lcsc": f"C{i}"} for i in range(17)},
             "nets": {}, "nc_pins": []}
    try:
        layout_schematic(board, _runtime(board))
    except EdaError:
        return
    raise AssertionError("应拒绝超出 A4 槽位的原理图")


def test_lqfp_and_crystal_sizes():
    assert package_size_mil("LQFP-48") == (420, 420)
    assert package_size_mil("XTAL-SMD-3225") == (160, 140)


def test_fine_pitch_profile_for_lqfp():
    board = _board_15()
    prof = _routing_profile(board)
    # 0.5 mm pitch: editor-first, so the own grid router is skipped.
    assert prof["fine_pitch"] is True


def test_default_profile_for_non_lqfp():
    board = {"instances": {"R1": {"kind": "resistor", "package": "0805"}}}
    prof = _routing_profile(board)
    assert prof["step"] == 10
