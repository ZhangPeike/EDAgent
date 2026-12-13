from pathlib import Path

from hwagent.circuits import build as build_circuit
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.pcbgen.placer import place
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")


def _board(prompt):
    spec = plan(prompt)
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    return built.board_doc


def _assert_ok(board, placements):
    o = board["board"]["outline"]
    assert len(placements) == len(board["instances"])
    # all inside the board (component center inside the outline inset)
    for ref, p in placements.items():
        assert -o["width_mm"] * 39.3700787 / 2 < p.x < o["width_mm"] * 39.3700787 / 2
        assert -o["height_mm"] * 39.3700787 / 2 < p.y < o["height_mm"] * 39.3700787 / 2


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


def test_placements_do_not_overlap():
    board = _board("555 呼吸灯")
    placements = place(board, CAT)

    def rect(ref):
        inst = board["instances"][ref]
        from hwagent.pcbgen.sizes import package_size_mil
        w, h = package_size_mil(inst["package"])
        p = placements[ref]
        return (p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2)

    boxes = {r: rect(r) for r in placements}
    refs = sorted(boxes)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            ax0, ay0, ax1, ay1 = boxes[a]
            bx0, by0, bx1, by1 = boxes[b]
            assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0, (a, b)
