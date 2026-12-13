import pytest

from hwagent.circuits import build
from hwagent.errors import UnsupportedRequest
from hwagent.planner.rules_fallback import plan


def test_ch340n_design_shape():
    spec = plan("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    d = build("ch340n_usb_uart_v1", spec)
    refs = {p.ref for p in d.parts}
    assert {"U1", "J1", "J2", "D1", "D2", "D3"} <= refs
    assert d.instances["U1"]["uart"] == {"tx": "6", "rx": "7"}
    assert d.instances["J2"]["uart"] == {"tx": "4", "rx": "3"}
    assert d.uart_links == [{"a": "U1", "b": "J2"}]


def test_ch340n_uart_cross_nets():
    spec = plan("CH340N 转串口")
    d = build("ch340n_usb_uart_v1", spec)
    assert "U1.6" in d.nets["UART_TX"] and "J2.3" in d.nets["UART_TX"]
    assert "U1.7" in d.nets["UART_RX"] and "J2.4" in d.nets["UART_RX"]


def test_ch340n_power_indicator_only_omits_tx_rx_leds():
    from hwagent.circuits import build

    spec = plan("CH340N 转串口")
    spec["design"]["params"]["indicators"] = ["power"]
    d = build("ch340n_usb_uart_v1", spec)
    refs = {p.ref for p in d.parts}
    assert refs == {"U1", "J1", "J2", "C1", "C2", "R1", "R2", "R3", "D1"}
    assert len(refs) == 9
    assert "D2" not in d.instances and "D3" not in d.instances
    assert "TX_A" not in d.nets and "RX_A" not in d.nets
    assert "PWR_A" in d.nets
    # Base UART wiring stays even without TX/RX indicators.
    assert d.nets["UART_TX"] == ["U1.6", "J2.3"]
    assert d.nets["UART_RX"] == ["U1.7", "J2.4"]
    drove = {p["led"] for p in d.peripherals if p.get("kind") == "led_drive"}
    assert drove == {"D1"}


def test_ch340n_empty_indicators_rejected():
    spec = plan("CH340N 转串口")
    spec["design"]["params"]["indicators"] = []
    with pytest.raises(UnsupportedRequest, match="indicators"):
        build("ch340n_usb_uart_v1", spec)


def test_ch340n_unknown_indicator_rejected():
    spec = plan("CH340N 转串口")
    spec["design"]["params"]["indicators"] = ["foo"]
    with pytest.raises(UnsupportedRequest, match="foo"):
        build("ch340n_usb_uart_v1", spec)


def test_uart_cross_rule_actually_runs():
    from hwagent.board import board_from_dict
    from hwagent.knowledge.checks import op_uart_cross

    spec = plan("CH340N 转串口")
    d = build("ch340n_usb_uart_v1", spec)
    doc = {"kind": "board-model", "board": {"name": "x"},
           "instances": d.instances, "nets": d.nets,
           "uart_links": d.uart_links}
    board = board_from_dict(doc)
    assert op_uart_cross(board, {}) == []

    swapped = {k: dict(v) for k, v in d.instances.items()}
    swapped["J2"] = dict(swapped["J2"])
    swapped["J2"]["uart"] = {"tx": "3", "rx": "4"}
    bad = board_from_dict({"kind": "board-model", "board": {"name": "x"},
                           "instances": swapped, "nets": d.nets,
                           "uart_links": d.uart_links})
    violations = op_uart_cross(bad, {})
    assert violations
    assert violations[0]["scope"] == "U1<->J2"
