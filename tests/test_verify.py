import json
from pathlib import Path

import yaml

from hwagent.circuits import build as build_circuit
from hwagent.knowledge import loader
from hwagent.ledger import build_ledger
from hwagent.netlist import build as build_netlist
from hwagent.parts.catalog import Catalog
from hwagent.parts.selector import select
from hwagent.planner.rules_fallback import plan
from hwagent.project import Project
from hwagent.safety import apply_files
from hwagent.verify.loop import verify_project

ROOT = Path(__file__).resolve().parents[1]
CAT_PATH = ROOT / "hardware-knowledge/parts/catalog.json"
CAT = Catalog.load(CAT_PATH)
RULES = ROOT / "hardware-knowledge/interfaces"


def _fresh_project(tmp_path):
    """Build a project directly; Task 10 must not depend on Task 11's pipeline."""
    p = Project.create(tmp_path / "p", "p", "555")
    spec = plan("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元")
    design = build_circuit(spec["design"]["circuit"], spec)
    sel = select(design.parts, CAT)
    built = build_netlist(spec, design, sel, CAT)
    ledger = build_ledger(spec, built.board_doc)
    loader.validate_doc(spec, "spec")
    loader.validate_doc(built.board_doc, "board-model")
    loader.validate_doc(ledger, "ledger")
    apply_files(p.root, {
        "requirements.yaml": yaml.safe_dump(spec, allow_unicode=True, sort_keys=False),
        "board.yaml": yaml.safe_dump(built.board_doc, allow_unicode=True,
                                     sort_keys=False),
        "constraints.yaml": yaml.safe_dump(ledger, allow_unicode=True,
                                           sort_keys=False),
        "netlist.json": json.dumps(built.netlist_doc, ensure_ascii=False, indent=2),
    }, "test-fixture")
    return p


def test_verify_555_passes_and_reports_eda_unverified(tmp_path):
    p = _fresh_project(tmp_path)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is True
    assert result.complete is False
    assert any("ERC" in u or "EDA" in u for u in result.unverified)
    assert result.metrics["cost_cny"] > 0
    assert result.metrics["area_mm2"] == 600


def test_verify_detects_missing_decoupling_and_repairs(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["peripherals"] = [x for x in board["peripherals"]
                            if x.get("kind") != "decoupling"]
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is True
    assert any(r["kind"] == "add_decoupling" for r in result.repairs)
    assert len([x for x in p.read_doc("board")["peripherals"]
                if x.get("kind") == "decoupling"]) == 1


def test_decoupling_repair_uses_cap_on_target_rail(tmp_path):
    """The repaired cap must physically bridge +5V and GND, not e.g. CONT."""
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["peripherals"] = [x for x in board["peripherals"]
                            if x.get("kind") != "decoupling"]
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is True
    deco = [x for x in p.read_doc("board")["peripherals"]
            if x.get("kind") == "decoupling"]
    assert len(deco) == 1
    assert deco[0]["source_ref"] in ("C3", "C4")
    assert deco[0]["source_ref"] != "C2"   # C2 sits on CONT, not +5V
    assert deco[0]["net"] == "+5V"


def test_decoupling_repair_refuses_offrail_only_caps(tmp_path):
    """No cap on +5V+GND => no fabricated repair, verify must fail."""
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    for ref in ("C3", "C4"):
        board["nets"]["+5V"] = [m for m in board["nets"]["+5V"]
                                if not m.startswith(ref + ".")]
    board["peripherals"] = [x for x in board["peripherals"]
                            if x.get("kind") != "decoupling"]
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    assert not any(r["kind"] == "add_decoupling" for r in result.repairs)
    interf = [c for c in result.checks if c.name == "interface_check"]
    assert interf and interf[0].status == "fail"


def test_verify_reports_failure_when_unfixable(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["nets"]["+5V"].append("U9.1")   # unknown ref
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT, max_rounds=3)
    assert result.passed is False
    assert result.rounds == 1  # no repair exists; report the actual attempt count
    assert any(c.status == "fail" for c in result.checks)


def test_verify_never_claims_pass_with_locked_violation(tmp_path):
    p = _fresh_project(tmp_path)
    ledger = p.read_doc("constraints")
    for c in ledger["constraints"]:
        if c["type"] == "board_outline":
            c["value"]["width_mm"] = 999
    p.write_doc("constraints", ledger)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    assert result.complete is False


def test_schema_failure_short_circuits_without_raising(tmp_path):
    p = _fresh_project(tmp_path)
    req = p.read_doc("requirements")
    del req["spec"]   # no longer matches the spec schema
    p.write_doc("requirements", req)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    assert result.rounds == 1
    assert any(c.name == "schema" and c.status == "fail" for c in result.checks)


def test_verify_enforces_locked_layer_count(tmp_path):
    p = _fresh_project(tmp_path)
    ledger = p.read_doc("constraints")
    for c in ledger["constraints"]:
        if c["id"] == "CONST-LAYER-001":
            c["value"]["layers"] = 4   # board model still says 2
    p.write_doc("constraints", ledger)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    failed = [c for c in result.checks
              if c.name == "locked_constraints" and c.status == "fail"]
    assert failed and "CONST-LAYER-001" in failed[0].details[0]


def test_selection_from_board_roundtrip(tmp_path):
    from hwagent.verify.loop import selection_from_board
    p = _fresh_project(tmp_path)
    sel = selection_from_board(p.read_doc("board"), CAT)
    assert sel.parts["U1"].part["lcsc"] == "C7707"


def test_malformed_board_short_circuits(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["instances"]["U1"] = "not-a-mapping"  # schema-valid object value
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    assert result.rounds == 1
    assert any(c.name == "schema" and c.status == "fail" for c in result.checks)


def test_max_rounds_must_be_positive(tmp_path):
    import pytest
    p = _fresh_project(tmp_path)
    with pytest.raises(ValueError):
        verify_project(p, [str(RULES)], CAT, max_rounds=0)


def test_cost_repair_persists_to_board(tmp_path, monkeypatch):
    from hwagent.parts.selector import SelectedPart, Selection
    from hwagent.verify import loop as loop_mod

    p = _fresh_project(tmp_path)
    ledger = p.read_doc("constraints")
    for c in ledger["constraints"]:
        if c.get("id") == "CONST-COST-001":
            c["value"]["cny"] = 0.0001   # force a cost failure every round
    p.write_doc("constraints", ledger)

    original = loop_mod.selection_from_board(p.read_doc("board"), CAT)
    swapped_parts = dict(original.parts)
    old = original.parts["R4"]
    swapped_parts["R4"] = SelectedPart(old.req, CAT.by_lcsc("C4046643"),
                                       old.alternatives)
    swapped = Selection(swapped_parts, original.warnings)

    def fake_repair(selection, limit):
        if selection.parts["R4"].part["lcsc"] == "C4046643":
            return None
        return swapped

    monkeypatch.setattr(loop_mod, "repair_cost", fake_repair)
    out = loop_mod.verify_project(p, [str(RULES)], CAT, selection=original)

    assert out.repairs and any(r["kind"] == "swap_part" for r in out.repairs)
    r4 = p.read_doc("board")["instances"]["R4"]
    assert r4["lcsc"] == "C4046643"
    assert r4["value"] == "100"
    assert "value_ohm" not in r4
    assert out.final_selection.parts["R4"].part["lcsc"] == "C4046643"


def test_repair_cost_swaps_to_cheaper_alternative():
    from hwagent.circuits.base import PartReq
    from hwagent.parts.selector import SelectedPart, Selection
    from hwagent.verify.repairs import repair_cost

    expensive = {"key": "exp", "lcsc": "C1000", "kind": "ic",
                 "mpn": "EXP", "package": "SOIC-8", "price_cny": 5.0,
                 "price_source": "estimate"}
    cheap = {"key": "cheap", "lcsc": "C1001", "kind": "ic",
             "mpn": "CHEAP", "value": "CHEAP", "package": "SOIC-8",
             "price_cny": 1.0, "price_source": "estimate"}
    sel = Selection({"U1": SelectedPart(PartReq("U1", "exp", "ic"),
                                        expensive, [cheap])})
    out = repair_cost(sel, 1.5)
    assert out is not None
    assert out.parts["U1"].part["lcsc"] == "C1001"


def test_repair_cost_skips_alternative_without_value():
    from hwagent.circuits.base import PartReq
    from hwagent.parts.selector import SelectedPart, Selection
    from hwagent.verify.repairs import repair_cost

    expensive = {"key": "exp", "lcsc": "C1000", "kind": "ic",
                 "mpn": "EXP", "value": "EXP", "package": "SOIC-8",
                 "price_cny": 5.0, "price_source": "estimate"}
    unparseable = {"key": "cheap", "lcsc": "C1001", "kind": "ic",
                   "mpn": "CHEAP", "package": "SOIC-8", "price_cny": 1.0,
                   "price_source": "estimate"}
    sel = Selection({"U1": SelectedPart(PartReq("U1", "exp", "ic"),
                                        expensive, [unparseable])})
    assert repair_cost(sel, 1.5) is None


def test_unknown_lcsc_fails_at_selection_stage(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["instances"]["R4"]["lcsc"] = "C9999999"
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    assert result.rounds == 1
    schema = [c for c in result.checks if c.name == "schema"]
    assert schema and schema[0].status == "fail"
    assert any("C9999999" in d and "LCSC" in d for d in schema[0].details)


def test_no_rules_fails_interface_check(tmp_path):
    p = _fresh_project(tmp_path)
    result = verify_project(p, ["/nonexistent/rules"], CAT)
    assert result.passed is False
    interf = [c for c in result.checks if c.name == "interface_check"]
    assert interf and interf[0].status == "fail"
    assert any("没有可执行规则" in d for d in interf[0].details)


def test_bad_peripheral_op_error_fails_instead_of_passing(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["peripherals"] = ["bad"]   # schema-valid array of non-mapping entries
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    interf = [c for c in result.checks if c.name == "interface_check"]
    assert interf and interf[0].status == "fail"
    assert any("规则执行失败" in d for d in interf[0].details)


def test_verify_enforces_locked_outline_shape(tmp_path):
    p = _fresh_project(tmp_path)
    board = p.read_doc("board")
    board["board"]["outline"]["shape"] = "round"   # ledger locks "rect"
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    failed = [c for c in result.checks
              if c.name == "locked_constraints" and c.status == "fail"]
    assert failed and "shape" in failed[0].details[0]


def test_verify_checks_every_locked_outline_key(tmp_path):
    p = _fresh_project(tmp_path)
    ledger = p.read_doc("constraints")
    board = p.read_doc("board")
    for c in ledger["constraints"]:
        if c["type"] == "board_outline":
            c["value"]["diameter_mm"] = 25
    board["board"]["outline"]["diameter_mm"] = 30   # differs from the lock
    p.write_doc("constraints", ledger)
    p.write_doc("board", board)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    failed = [c for c in result.checks
              if c.name == "locked_constraints" and c.status == "fail"]
    assert failed and "diameter_mm" in failed[0].details[0]


def test_unknown_locked_type_fails_closed(tmp_path):
    p = _fresh_project(tmp_path)
    ledger = p.read_doc("constraints")
    ledger["constraints"].append({
        "id": "CONST-UNKNOWN-001", "type": "thermal_envelope",
        "value": {"max_c": 40}, "locked": True, "source": "user"})
    p.write_doc("constraints", ledger)
    result = verify_project(p, [str(RULES)], CAT)
    assert result.passed is False
    failed = [c for c in result.checks
              if c.name == "locked_constraints" and c.status == "fail"]
    assert failed and any("无法校验" in d for d in failed[0].details)
