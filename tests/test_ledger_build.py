from hwagent.ledger import build_ledger, check_locked, validate_ledger


def _spec():
    return {"spec": {"dimensions": {"max_mm": [30, 20], "layers": 2},
                     "cost": {"cny_max": 10}}}


def _board():
    return {"instances": {"U1": {"lcsc": "C7707", "kind": "ic"},
                          "J1": {"lcsc": "C165948", "kind": "connector"}},
            "nets": {"+5V": ["J1.A4B9", "U1.8"], "GND": ["J1.A1B12", "U1.1"]}}


def test_ledger_locks_user_dimensions():
    doc = build_ledger(_spec(), _board())
    validate_ledger(doc)
    outline = [c for c in doc["constraints"] if c["type"] == "board_outline"][0]
    assert outline["locked"] is True
    assert outline["value"]["width_mm"] == 30
    assert outline["source"] == "user"


def test_component_selection_is_not_locked_by_default():
    doc = build_ledger(_spec(), _board())
    sel = [c for c in doc["constraints"] if c["type"] == "component_selection"]
    assert len(sel) == 2 and all(c["locked"] is False for c in sel)


def test_locked_conflict_detected():
    doc = build_ledger(_spec(), _board())
    conflicts = check_locked(doc, [
        {"type": "board_outline", "value": {"width_mm": 40, "height_mm": 30}},
        {"type": "cost_limit", "value": {"cny": 20}},
    ])
    assert len(conflicts) == 1
    assert "board_outline" in conflicts[0]["constraint_type"]


def test_same_value_is_not_conflict():
    doc = build_ledger(_spec(), _board())
    assert check_locked(doc, [{"type": "board_outline",
                               "value": {"width_mm": 30, "height_mm": 20}}]) == []


def test_id_match_with_wrong_type_still_conflicts():
    doc = build_ledger(_spec(), _board())
    conflicts = check_locked(doc, [{
        "id": "CONST-BOARD-001", "type": "outline",
        "value": {"width_mm": 40, "height_mm": 30}}])
    assert len(conflicts) == 1
    assert conflicts[0]["constraint_id"] == "CONST-BOARD-001"


def test_shape_only_change_conflicts():
    doc = build_ledger(_spec(), _board())
    conflicts = check_locked(doc, [{
        "type": "board_outline", "value": {"shape": "round"}}])
    assert len(conflicts) == 1


def _constraint(doc, ctype):
    return [c for c in doc["constraints"] if c["type"] == ctype][0]


def test_default_dimensions_marked_derived():
    from hwagent.planner.rules_fallback import plan

    doc = build_ledger(plan("555 呼吸灯"), _board())
    outline = _constraint(doc, "board_outline")
    assert outline["source"] == "derived"
    assert outline["origin"].startswith("默认假设：")
    assert "板框" in outline["origin"]
    assert _constraint(doc, "cost_limit")["source"] == "derived"


def test_explicit_dimensions_marked_user():
    from hwagent.planner.rules_fallback import plan

    doc = build_ledger(plan("555 呼吸灯，板子 30x20mm，成本 10 元"), _board())
    assert _constraint(doc, "board_outline")["source"] == "user"
    assert _constraint(doc, "board_outline")["origin"] == "用户构想指定"


def test_llm_provenance_marked_derived():
    spec = {"spec": {"dimensions": {"max_mm": [30, 20], "layers": 2},
                     "cost": {"cny_max": 10}},
            "assumptions": [], "provenance": {"planner": "llm"}}
    doc = build_ledger(spec, _board())
    outline = _constraint(doc, "board_outline")
    assert outline["source"] == "derived"
    assert outline["origin"] == "LLM 提案（已校验）"
    assert _constraint(doc, "layer_count")["origin"] == "LLM 提案（已校验）"


def test_accepted_llm_proposal_marks_outline_derived(monkeypatch):
    """End-to-end: the orchestrator stamps provenance that build_ledger reads."""
    from hwagent.config import Config
    from hwagent.planner import llm
    from hwagent.planner import plan as plan_mod

    proposal = {
        "schema_version": 1,
        "kind": "spec",
        "spec": {
            "input": {"vin_nominal_v": 5.0, "source": "USB"},
            "loads": [{"name": "LED", "current_ma": 20}],
            "interfaces": [{"kind": "usb", "connector": "USB-C"}],
            "environment": {"temp_c": "0..40"},
            "dimensions": {"max_mm": [30, 20], "layers": 2},
            "cost": {"cny_max": 10},
            "certification": [],
            "mounting": {},
            "lifecycle": {"target": "prototype"},
        },
        "design": {"circuit": "ne555_blinker_v1", "params": {"period_s": 2.0}},
    }
    monkeypatch.setattr(llm, "_post_json", lambda *a, **k: proposal)
    outcome = plan_mod.plan("555 呼吸灯", Config(base_url="http://x", api_key="k"))
    assert outcome.source == "llm"
    assert outcome.doc["provenance"]["planner"] == "llm"
    outline = _constraint(build_ledger(outcome.doc, {}), "board_outline")
    assert outline["source"] == "derived"
    assert "LLM" in outline["origin"]
