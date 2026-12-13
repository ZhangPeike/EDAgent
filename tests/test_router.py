from hwagent.pcbgen.router import PadInfo, route


def _board(w=1200, h=800):
    return {"board": {"outline": {"shape": "rect", "width_mm": w / 39.3700787,
                                  "height_mm": h / 39.3700787}},
            "instances": {}, "nets": {}}


def test_two_pad_net_routes():
    pads = [PadInfo("U1", "1", -200, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 200, 0, 40, 40, "N1", 1)]
    res = route(_board(), pads, {"N1": ["U1.1", "U2.1"]})
    assert res.unrouted == []
    assert res.tracks


def test_wall_detours():
    pads = [PadInfo("U1", "1", -300, 0, 40, 40, "N1", 1),
            PadInfo("U2", "1", 300, 0, 40, 40, "N1", 1)]
    # a wall of another net blocks the direct path; a gap exists at y=+200
    wall = [PadInfo("WALL", str(i), x, y, 40, 40, "N2", 1)
            for i, (x, y) in enumerate((x, y) for x in range(-100, 101, 40)
                                       for y in range(-200, 201, 40)
                                       if abs(y) < 200 or x > 100)]
    res = route(_board(), pads + wall, {"N1": ["U1.1", "U2.1"],
                                        "N2": [f"WALL.{i}" for i in range(len(wall))]})
    assert res.unrouted == []
    assert res.tracks


def test_crossing_uses_via():
    pads = [PadInfo("A1", "1", -200, 0, 40, 40, "A", 1),
            PadInfo("A2", "1", 200, 0, 40, 40, "A", 1),
            PadInfo("B1", "1", 0, -200, 40, 40, "B", 1),
            PadInfo("B2", "1", 0, 200, 40, 40, "B", 1)]
    res = route(_board(), pads, {"A": ["A1.1", "A2.1"], "B": ["B1.1", "B2.1"]})
    assert res.unrouted == []
    # at least one net must switch layers to cross
    assert res.vias


def test_555_signal_nets_route():
    from pathlib import Path
    from hwagent.circuits import build as build_circuit
    from hwagent.netlist import build as build_netlist
    from hwagent.parts.catalog import Catalog
    from hwagent.parts.selector import select
    from hwagent.pcbgen.placer import place
    from hwagent.planner.rules_fallback import plan

    root = Path(__file__).resolve().parents[1]
    cat = Catalog.load(root / "hardware-knowledge/parts/catalog.json")
    spec = plan("555 呼吸灯")
    design = build_circuit("ne555_blinker_v1", spec)
    sel = select(design.parts, cat)
    board = build_netlist(spec, design, sel, cat).board_doc
    placements = place(board, cat)
    pads = []
    for ref, inst in board["instances"].items():
        from hwagent.pcbgen.sizes import package_size_mil
        w, h = package_size_mil(inst["package"])
        p = placements[ref]
        # synthetic 2-pin/4-pin pad fan for router-only testing
        for k, pin in enumerate(("1", "2")):
            pads.append(PadInfo(ref, pin, p.x, p.y + (k - 0.5) * h * 0.6,
                                max(30, w * 0.3), max(30, h * 0.3),
                                (board["nets"].get("+5V") and
                                 next((n for n, ms in board["nets"].items()
                                       if f"{ref}.{pin}" in ms), "")), 1))
    res = route(board, pads, board["nets"])
    # GND is poured; all other nets must route
    assert set(res.unrouted) <= {"GND"}
