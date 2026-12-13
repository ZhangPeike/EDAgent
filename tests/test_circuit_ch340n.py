from hwagent.circuits import build
from hwagent.planner.rules_fallback import plan


def test_ch340n_design_shape():
    spec = plan("USB Type-C转串口模块，用CH340N，带电源指示灯和TX/RX指示灯")
    d = build("ch340n_usb_uart_v1", spec)
    refs = {p.ref for p in d.parts}
    assert {"U1", "J1", "J2", "D1", "D2", "D3"} <= refs
    assert d.instances["U1"]["uart"] == {"tx": "TXD", "rx": "RXD"}
    assert d.instances["J2"]["uart"] == {"tx": "TXD", "rx": "RXD"}
    assert d.uart_links == [{"a": "U1", "b": "J2"}]


def test_ch340n_uart_cross_nets():
    spec = plan("CH340N 转串口")
    d = build("ch340n_usb_uart_v1", spec)
    assert "U1.6" in d.nets["UART_TX"] and "J2.3" in d.nets["UART_TX"]
    assert "U1.7" in d.nets["UART_RX"] and "J2.4" in d.nets["UART_RX"]
