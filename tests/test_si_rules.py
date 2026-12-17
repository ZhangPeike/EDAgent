"""End-to-end HSI rule scenarios + golden check_path output."""
from hwagent.board import BoardModel
from hwagent.knowledge.checks import run_op
from hwagent.knowledge.interface_check import check_path


def _board(**extra):
    doc = {"schema_version": 1, "kind": "board-model", "board": {"name": "si_test"},
           "instances": {}, "nets": {}}
    doc.update(extra)
    return BoardModel(doc)


def test_impedance_target_deviation_flagged():
    b = _board(net_attributes={"USB_DP": {"net_class": "usb_diff", "impedance_ohm": 70}})
    v = run_op("impedance_target", b, {"net_classes": {"usb_diff": {"z0_ohm": 90, "tol_pct": 15}}})
    assert len(v) == 1 and v[0]["scope"] == "USB_DP"


def test_transmission_line_termination_flagged():
    b = _board(net_attributes={"CLK": {"length_mm": 300, "rise_time_ps": 3500, "termination": "none"}})
    v = run_op("transmission_line_termination", b, {"er": 4.0, "topology": "microstrip"})
    assert len(v) == 1
    # terminated net passes
    b2 = _board(net_attributes={"CLK": {"length_mm": 300, "rise_time_ps": 3500, "termination": "source"}})
    assert run_op("transmission_line_termination", b2, {"er": 4.0, "topology": "microstrip"}) == []


def test_intra_pair_skew_flagged():
    b = _board(net_attributes={"D_P": {"pair": "D1", "length_mm": 100.0},
                               "D_N": {"pair": "D1", "length_mm": 101.0}})
    v = run_op("intra_pair_skew", b, {"max_skew_mm": 0.15})
    assert len(v) == 1 and v[0]["scope"] == "D1"


def test_stackup_reference_plane_flagged():
    good = _board(stackup={"layer_count": 4, "layers": [
        {"layer": 1, "type": "signal"}, {"layer": 2, "type": "plane"},
        {"layer": 3, "type": "plane"}, {"layer": 4, "type": "signal"}]})
    assert run_op("stackup_reference_plane", good, {}) == []
    bad = _board(stackup={"layer_count": 3, "layers": [
        {"layer": 1, "type": "signal"}, {"layer": 2, "type": "signal"},
        {"layer": 3, "type": "plane"}]})
    assert len(run_op("stackup_reference_plane", bad, {})) == 1


def test_pd_target_impedance_flagged():
    b = _board(supply={"rails": [{"name": "+3V3", "target_z_mohm": 150}]})
    v = run_op("pd_target_impedance", b, {"delta_v": 0.05, "delta_i": 0.5})
    assert len(v) == 1 and v[0]["scope"] == "+3V3"


def test_missing_si_fields_pass_silently():
    """Boards without SI data must not regress (not-applicable == pass)."""
    b = _board()
    for op, params in [
        ("impedance_target", {"net_classes": {"se50": {"z0_ohm": 50, "tol_pct": 10}}}),
        ("transmission_line_termination", {}),
        ("intra_pair_skew", {}),
        ("stackup_reference_plane", {}),
        ("pd_target_impedance", {"delta_v": 0.05, "delta_i": 0.5}),
        ("crosstalk_spacing", {}),
    ]:
        assert run_op(op, b, params) == [], op


def test_check_path_golden(tmp_path):
    import pathlib
    board = {
        "schema_version": 1, "kind": "board-model", "board": {"name": "g"},
        "instances": {}, "nets": {},
        "net_attributes": {
            "USB_DP": {"net_class": "usb_diff", "impedance_ohm": 70, "length_mm": 20,
                       "rise_time_ps": 1000, "termination": "none"},
            "CLK": {"length_mm": 300, "rise_time_ps": 3500, "termination": "none"},
        },
    }
    p = pathlib.Path(tmp_path) / "golden.yaml"
    import yaml
    p.write_text(yaml.safe_dump(board), encoding="utf-8")
    from hwagent.board import load_board
    result = check_path(load_board(str(p)), ["hardware-knowledge/interfaces"])
    ids = {f.get("rule_id") for f in result["findings"]}
    assert "HSI-001" in ids and "HSI-002" in ids
