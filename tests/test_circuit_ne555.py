from hwagent.circuits import build
from hwagent.circuits.ne555 import choose_timer
from hwagent.planner.rules_fallback import plan
from hwagent.tools import calc


def test_timer_choice_hits_two_seconds():
    ra, rb, ct = choose_timer(2.0)
    period = calc.astable_period(ra, rb, ct)
    assert abs(period - 2.0) / 2.0 < 0.10  # TMR-001 tolerance
    assert ra == 100_000


def test_555_design_shape():
    spec = plan("5V USB 555 呼吸灯，板子 30x20mm，成本 10 元")
    d = build("ne555_blinker_v1", spec)
    refs = {p.ref for p in d.parts}
    assert {"U1", "Q1", "J1", "D1"} <= refs
    assert "CAP" in d.nets and "LED_K" in d.nets
    assert len(d.nets["CAP"]) >= 5
    kinds = {p.get("kind") for p in d.peripherals}
    assert {"decoupling", "timing_rc", "led_drive"} <= kinds


def test_555_timer_net_has_no_bjt():
    spec = plan("555 呼吸灯")
    d = build("ne555_blinker_v1", spec)
    assert d.instances["Q1"]["kind"] == "mosfet"
    assert not any(d.instances[m.split(".")[0]]["kind"] == "bjt"
                   for m in d.nets["CAP"])


def test_timer_choice_uses_verified_1m5():
    ra, rb, ct = choose_timer(2.0)
    assert ra == 100_000 and rb == 1_500_000 and ct == 1e-6


def test_unreachable_period_rejected():
    import pytest
    from hwagent.errors import UnsupportedRequest
    with pytest.raises(UnsupportedRequest):
        choose_timer(5.0)


def test_reset_tied_high():
    d = build("ne555_blinker_v1", plan("555 呼吸灯"))
    assert "U1.4" in d.nets["+5V"]
    assert "U1.4" not in d.nc_pins


def test_part_keys_match_values():
    d = build("ne555_blinker_v1", plan("555 呼吸灯"))
    parts = {p.ref: p for p in d.parts}
    assert parts["R2"].key == "res_1m5_0805" and parts["R2"].value == "1.5M"
    assert parts["C1"].key == "cap_1uf_0805" and parts["C1"].value == "1uF"


def test_two_point_five_seconds_rejected():
    import pytest
    from hwagent.errors import UnsupportedRequest
    with pytest.raises(UnsupportedRequest):
        choose_timer(2.5)


def test_short_period_uses_100nf_part():
    doc = plan("555 呼吸灯")
    doc["design"]["params"]["period_s"] = 0.2
    d = build("ne555_blinker_v1", doc)
    parts = {p.ref: p for p in d.parts}
    assert parts["C1"].key == "cap_100nf_0805"
    assert parts["C1"].value == "100nF"


def test_non_red_led_color_rejected():
    import pytest
    from hwagent.errors import UnsupportedRequest

    doc = plan("555 呼吸灯")
    doc["design"]["params"]["led_color"] = "green"
    with pytest.raises(UnsupportedRequest) as exc:
        build("ne555_blinker_v1", doc)
    assert "红色" in str(exc.value)
