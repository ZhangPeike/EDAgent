from pathlib import Path

import pytest

from hwagent.circuits import build as build_circuit
from hwagent.eda.base import mm_to_mil
from hwagent.errors import DesignError
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.placer import place
from hwagent.pcbgen.sizes import package_size_mil
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _board(prompt):
    spec = plan(prompt)
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    return built.board_doc


def _bbox(board, placements, ref):
    w, h = package_size_mil(board["instances"][ref]["package"])
    p = placements[ref]
    return (p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2)


def _assert_ok(board, placements):
    o = board["board"]["outline"]
    w = mm_to_mil(o["width_mm"])
    h = mm_to_mil(o["height_mm"])
    x0, y0, x1, y1 = -w / 2, -h / 2, w / 2, h / 2
    assert len(placements) == len(board["instances"])
    # every full courtyard bbox is inside the board outline
    for ref in placements:
        bx0, by0, bx1, by1 = _bbox(board, placements, ref)
        assert x0 <= bx0 and bx1 <= x1 and y0 <= by0 and by1 <= y1, ref


def _assert_no_overlap(board, placements):
    boxes = {r: _bbox(board, placements, r) for r in placements}
    refs = sorted(boxes)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            ax0, ay0, ax1, ay1 = boxes[a]
            bx0, by0, bx1, by1 = boxes[b]
            assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0, (a, b)


def test_555_placement_inside_board():
    board = _board("555 呼吸灯")
    placements = place(board, CAT)
    _assert_ok(board, placements)
    assert placements["J1"].x < 0  # USB-C on the left edge


def test_ch340n_placement_inside_board():
    board = _board("CH340N 转串口")
    placements = place(board, CAT)
    _assert_ok(board, placements)
    assert placements["J1"].x < 0 and placements["J2"].x > 0
    # J2 is anchored against the right board edge, not merely in the right half.
    board_right = mm_to_mil(board["board"]["outline"]["width_mm"]) / 2
    assert board_right - _bbox(board, placements, "J2")[2] <= 30


def test_placements_do_not_overlap():
    board = _board("555 呼吸灯")
    placements = place(board, CAT)
    _assert_no_overlap(board, placements)


def test_too_small_board_raises():
    board = _board("555 呼吸灯 9x30mm")
    with pytest.raises(DesignError):
        place(board, CAT)


def test_ch340n_no_overlap_and_edges():
    board = _board("CH340N 转串口")
    placements = place(board, CAT)
    _assert_ok(board, placements)
    _assert_no_overlap(board, placements)
    assert placements["J1"].x < 0 and placements["J2"].x > 0
