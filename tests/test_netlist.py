from pathlib import Path

from hwagent.circuits import build as build_circuit
from hwagent.knowledge.interface_check import check_path
from hwagent.netlist import build, to_protel, validate_consistency
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.planner.rules_fallback import plan

ROOT = Path(__file__).resolve().parents[1]
CAT = Catalog.load(ROOT / "hardware-knowledge/parts/catalog.json")
RULES = ROOT / "hardware-knowledge/interfaces"


def _build(prompt):
    spec = plan(prompt)
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    return spec, build(spec, design, sel, CAT)


def test_555_board_builds_and_passes_rules():
    spec, res = _build("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元")
    assert len(res.board_doc["instances"]) == 14
    assert len(res.board_doc["nets"]) == 10
    assert validate_consistency(res.board_doc, CAT) == []
    from hwagent.board import board_from_dict
    check = check_path(board_from_dict(res.board_doc), [str(RULES)])
    assert check["summary"]["pass"] is True


def test_ch340n_board_builds_and_passes_uart_cross():
    spec, res = _build("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    assert len(res.board_doc["instances"]) == 13
    assert len(res.board_doc["nets"]) == 12
    assert validate_consistency(res.board_doc, CAT) == []
    from hwagent.board import board_from_dict
    check = check_path(board_from_dict(res.board_doc), [str(RULES)])
    assert check["summary"]["pass"] is True
    assert not [f for f in check["findings"] if f["rule_id"] == "BUS-001"]


def test_consistency_rejects_unknown_ref():
    _, res = _build("555 呼吸灯")
    bad = {"instances": res.board_doc["instances"],
           "nets": dict(res.board_doc["nets"]), "nc_pins": []}
    bad["nets"]["GND"] = bad["nets"]["GND"] + ["U9.1"]
    errs = validate_consistency(bad, CAT)
    assert any("U9" in e for e in errs)


def test_protel_export_contains_nets():
    _, res = _build("555 呼吸灯")
    text = to_protel(res.netlist_doc)
    assert "(GND" in text and "(CAP" in text and "U1 6" in text
