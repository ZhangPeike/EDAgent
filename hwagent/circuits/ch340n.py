"""CH340N USB Type-C -> 5V UART bridge with power/TX/RX indicators.

Pin map verified live (lceda-pro 4.1.126, 2026-12-13):
CH340N C2977777: 1=UD+ 2=UD- 3=GND 4=RTS# 5=VCC 6=TXD 7=RXD 8=V3
Type-C C165948: A6/B6=D+ A7/B7=D- A5=CC1 B5=CC2 A4B9/B4A9=VBUS
"""
from __future__ import annotations

from ..errors import UnsupportedRequest
from .base import CircuitDesign, PartReq

_INDICATORS = ("power", "tx", "rx")


def _resolve_indicators(raw) -> list[str]:
    """None means all three; otherwise a non-empty subset of the known LEDs."""
    if raw is None:
        return list(_INDICATORS)
    if not isinstance(raw, (list, tuple)) or not raw:
        raise UnsupportedRequest(
            "指示灯配置 indicators 必须是非空的 power/tx/rx 子集；"
            f"收到 {raw!r}")
    unknown = [x for x in raw if x not in _INDICATORS]
    if unknown:
        raise UnsupportedRequest(
            "未知的指示灯类型: " + "、".join(map(str, unknown))
            + "；仅支持 power、tx、rx")
    return list(raw)


def build_ch340n(spec_doc: dict) -> CircuitDesign:
    params = (spec_doc.get("design") or {}).get("params") or {}
    indicators = _resolve_indicators(params.get("indicators"))
    have = set(indicators)

    parts = [
        PartReq("U1", "ch340n_sop8", "ic", "CH340N", "usb_uart_bridge"),
        PartReq("J1", "usb_c_16p", "connector", "TYPE-C-31-M-12", "usb_device"),
        PartReq("J2", "hdr_1x4_254", "connector", "PZ254-1-04-Z-8.5", "uart_header"),
        PartReq("C1", "cap_100nf_0805", "cap", "100nF", "vcc_decoupling"),
        PartReq("C2", "cap_100nf_0805", "cap", "100nF", "v3_decoupling"),
        PartReq("R1", "res_5k1_0805", "resistor", "5.1k", "cc1_pulldown"),
        PartReq("R2", "res_5k1_0805", "resistor", "5.1k", "cc2_pulldown"),
    ]
    # Keep the default (power+tx+rx) ordering stable: R3,R4,R5,D1,D2,D3.
    if "power" in have:
        parts.append(PartReq("R3", "res_2k4_0805", "resistor", "2.4k",
                             "power_led_limit"))
    if "tx" in have:
        parts.append(PartReq("R4", "res_2k4_0805", "resistor", "2.4k",
                             "tx_led_limit"))
    if "rx" in have:
        parts.append(PartReq("R5", "res_2k4_0805", "resistor", "2.4k",
                             "rx_led_limit"))
    if "power" in have:
        parts.append(PartReq("D1", "led_red_0805", "led", "red", "power_led"))
    if "tx" in have:
        parts.append(PartReq("D2", "led_red_0805", "led", "red", "tx_led"))
    if "rx" in have:
        parts.append(PartReq("D3", "led_red_0805", "led", "red", "rx_led"))

    plus5 = ["J1.A4B9", "J1.B4A9", "U1.5", "C1.2", "J2.1"]
    gnd = ["J1.A1B12", "J1.B1A12", "J1.1", "J1.2", "J1.3", "J1.4",
           "U1.3", "C1.1", "C2.1", "R1.2", "R2.2", "J2.2"]
    uart_tx = ["U1.6", "J2.3"]
    uart_rx = ["U1.7", "J2.4"]
    if "power" in have:
        plus5.append("R3.1")
        gnd.append("D1.2")      # power LED is always-on to GND
    if "tx" in have:
        plus5.append("R4.1")
        uart_tx.append("D2.2")  # low-level lit: cathode on TXD
    if "rx" in have:
        plus5.append("R5.1")
        uart_rx.append("D3.2")  # low-level lit: cathode on RXD

    nets = {
        "+5V": plus5,
        "GND": gnd,
        "CC1": ["J1.A5", "R1.1"],
        "CC2": ["J1.B5", "R2.1"],
        "V3": ["U1.8", "C2.2"],
        "USB_DP": ["J1.A6", "J1.B6", "U1.1"],
        "USB_DN": ["J1.A7", "J1.B7", "U1.2"],
        "UART_TX": uart_tx,
        "UART_RX": uart_rx,
    }
    if "power" in have:
        nets["PWR_A"] = ["R3.2", "D1.1"]
    if "tx" in have:
        nets["TX_A"] = ["R4.2", "D2.1"]
    if "rx" in have:
        nets["RX_A"] = ["R5.2", "D3.1"]

    instances = {
        "U1": {"kind": "ic", "value": "CH340N", "rail": "+5V",
               "current_ma": 12, "uart": {"tx": "6", "rx": "7"}},
        "J1": {"kind": "connector", "value": "TYPE-C-31-M-12"},
        "J2": {"kind": "connector", "value": "PZ254-1-04-Z-8.5",
               "uart": {"tx": "4", "rx": "3"}},
        "C1": {"kind": "cap", "value": "100nF"},
        "C2": {"kind": "cap", "value": "100nF"},
        "R1": {"kind": "resistor", "value": "5.1k", "value_ohm": 5100},
        "R2": {"kind": "resistor", "value": "5.1k", "value_ohm": 5100},
    }
    if "power" in have:
        instances["R3"] = {"kind": "resistor", "value": "2.4k",
                           "value_ohm": 2400}
        instances["D1"] = {"kind": "led", "value": "red"}
    if "tx" in have:
        instances["R4"] = {"kind": "resistor", "value": "2.4k",
                           "value_ohm": 2400}
        instances["D2"] = {"kind": "led", "value": "red"}
    if "rx" in have:
        instances["R5"] = {"kind": "resistor", "value": "2.4k",
                           "value_ohm": 2400}
        instances["D3"] = {"kind": "led", "value": "red"}

    peripherals = [
        {"kind": "decoupling", "for": "U1", "value": "100nF",
         "net": "+5V", "distance_mm": 2.0},
    ]
    for led, ok in (("D1", "power"), ("D2", "tx"), ("D3", "rx")):
        if ok in have:
            peripherals.append({"kind": "led_drive", "led": led, "vs": 5.0,
                                "vf": 1.9, "r_ohm": 2400})

    supply = {"rails": [{"name": "+5V", "source": "USB_VBUS",
                         "capacity_ma": 500, "tolerance": "±5%"}]}
    assumptions = list(spec_doc.get("assumptions") or [])
    if {"tx", "rx"} & have:
        assumptions.append({
            "id": f"A{len(assumptions)+1}",
            "text": "指示灯为低电平点亮：TX/RX LED 阴极接 TXD/RXD",
            "impact": "空闲时 LED 熄灭；若需要常亮指示，改为接 GND",
            "needs_user": False,
        })
    return CircuitDesign(
        template="ch340n_usb_uart_v1",
        parts=parts,
        nets=nets,
        peripherals=peripherals,
        supply=supply,
        instances=instances,
        assumptions=assumptions,
        params={"indicators": indicators},
        nc_pins=["U1.4", "J1.A8", "J1.B8"],
        uart_links=[{"a": "U1", "b": "J2"}],
        level_pairs=[],
    )
