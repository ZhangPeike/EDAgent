"""STM32F103C8T6 minimum system: LED, button, UART log, SWD (design §6 case ④).

Deterministic topology. Pin numbers are the LQFP48 DS5319 Rev 20 Figure 8
values (PA9=30, PA10=31, PA13=34, PA14=37, BOOT0=44, PD0/PD1=5/6).
"""
from __future__ import annotations

from .base import CircuitDesign, PartReq

MCU = "STM32F103C8T6"
UART_BAUD = 115_200

PARTS = [
    PartReq("U1", "stm32f103c8t6_lqfp48", "mcu", MCU, "mcu"),
    PartReq("Y1", "xtal_8m_3225", "crystal", "8MHz", "hse"),
    PartReq("C1", "cap_20pf_0805", "cap", "20pF", "hse_load"),
    PartReq("C2", "cap_20pf_0805", "cap", "20pF", "hse_load"),
    PartReq("C3", "cap_100nf_0805", "cap", "100nF", "vdd_decouple"),
    PartReq("C4", "cap_100nf_0805", "cap", "100nF", "vdd_decouple"),
    PartReq("C5", "cap_100nf_0805", "cap", "100nF", "vdd_decouple"),
    PartReq("C6", "cap_1uf_0805", "cap", "1uF", "bulk"),
    PartReq("R1", "res_10k_0805", "resistor", "10k", "nrst_pullup"),
    PartReq("R2", "res_10k_0805", "resistor", "10k", "boot0_pulldown"),
    PartReq("R3", "res_2k4_0805", "resistor", "2.4k", "led_limit"),
    PartReq("D1", "led_red_0805", "led", "red", "status_led"),
    PartReq("SW1", "sw_tact_ts1187", "switch", "TS-1187A-B-E-B", "user_button"),
    PartReq("J1", "hdr_1x4_254", "connector", "SWD", "swd"),
    PartReq("J2", "hdr_1x4_254", "connector", "UART", "uart_log"),
]

NETS = {
    "+3V3": ["J1.1", "J2.1", "U1.1", "U1.9", "U1.24", "U1.36", "U1.48",
             "C3.1", "C4.1", "C5.1", "C6.1", "R1.1", "R3.1"],
    "GND": ["J1.4", "J2.4", "U1.8", "U1.23", "U1.35", "U1.47",
            "C1.2", "C2.2", "C3.2", "C4.2", "C5.2", "C6.2",
            "R2.2", "SW1.3", "SW1.4"],
    "HSE_IN": ["U1.5", "Y1.1", "C1.1"],
    "HSE_OUT": ["U1.6", "Y1.2", "C2.1"],
    "NRST": ["U1.7", "R1.2"],
    "BOOT0": ["U1.44", "R2.1"],
    "UART1_TX": ["U1.30", "J2.2"],
    "UART1_RX": ["U1.31", "J2.3"],
    "SWDIO": ["U1.34", "J1.2"],
    "SWCLK": ["U1.37", "J1.3"],
    "BTN1": ["U1.10", "SW1.1", "SW1.2"],
    "LED_A": ["R3.2", "D1.1"],
    "LED_K": ["D1.2", "U1.2"],
}

# board-level pin mux table: the sole fact source for silicon.yaml
MCU_SIGNALS = {
    "1": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "2": {"signal": "LED1", "net": "LED_K", "mode": "OUTPUT_PP", "init": "LOW"},
    "5": {"signal": "OSC_IN", "net": "HSE_IN", "mode": "INPUT_ANALOG", "alternate": "HSE"},
    "6": {"signal": "OSC_OUT", "net": "HSE_OUT", "mode": "AF_PP", "alternate": "HSE"},
    "7": {"signal": "NRST", "net": "NRST", "mode": "RESET"},
    "8": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "9": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "10": {"signal": "BTN1", "net": "BTN1", "mode": "INPUT_PULLUP", "init": "HIGH"},
    "23": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "24": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "30": {"signal": "USART1_TX", "net": "UART1_TX", "mode": "AF_PP", "alternate": "USART1"},
    "31": {"signal": "USART1_RX", "net": "UART1_RX", "mode": "INPUT_FLOATING", "alternate": "USART1"},
    "34": {"signal": "SWDIO", "net": "SWDIO", "mode": "AF_PP", "alternate": "SYS"},
    "35": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "36": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
    "37": {"signal": "SWCLK", "net": "SWCLK", "mode": "AF_PP", "alternate": "SYS"},
    "44": {"signal": "BOOT0", "net": "BOOT0", "mode": "INPUT_PULLDOWN"},
    "47": {"signal": "VSS", "net": "GND", "mode": "POWER"},
    "48": {"signal": "VDD", "net": "+3V3", "mode": "POWER"},
}

NC_PINS = ["U1.3", "U1.4", "U1.11", "U1.12", "U1.13", "U1.14", "U1.15",
           "U1.16", "U1.17", "U1.18", "U1.19", "U1.20", "U1.21", "U1.22",
           "U1.25", "U1.26", "U1.27", "U1.28", "U1.29", "U1.32", "U1.33",
           "U1.38", "U1.39", "U1.40", "U1.41", "U1.42", "U1.43", "U1.45",
           "U1.46"]

INSTANCES = {
    "U1": {"kind": "mcu", "value": MCU, "mpn": MCU, "package": "LQFP-48",
           "rail": "+3V3", "current_ma": 30, "signals": MCU_SIGNALS},
    "Y1": {"kind": "crystal", "value": "8MHz"},
    "C1": {"kind": "cap", "value": "20pF", "value_nF": 0.02},
    "C2": {"kind": "cap", "value": "20pF", "value_nF": 0.02},
    "C3": {"kind": "cap", "value": "100nF", "value_nF": 100.0},
    "C4": {"kind": "cap", "value": "100nF", "value_nF": 100.0},
    "C5": {"kind": "cap", "value": "100nF", "value_nF": 100.0},
    "C6": {"kind": "cap", "value": "1uF", "value_nF": 1000.0},
    "R1": {"kind": "resistor", "value": "10k", "value_ohm": 10_000.0},
    "R2": {"kind": "resistor", "value": "10k", "value_ohm": 10_000.0},
    "R3": {"kind": "resistor", "value": "2.4k", "value_ohm": 2_400.0},
    "D1": {"kind": "led", "value": "red"},
    "SW1": {"kind": "switch", "value": "TS-1187A-B-E-B"},
    "J1": {"kind": "connector", "value": "SWD"},
    "J2": {"kind": "connector", "value": "UART"},
}


def build_stm32f103_min_v1(spec_doc: dict) -> CircuitDesign:
    params = (spec_doc.get("design") or {}).get("params") or {}
    assumptions = list(spec_doc.get("assumptions") or [])
    peripherals = [
        {"kind": "decoupling", "for": "U1", "value": "100nF",
         "net": "+3V3", "distance_mm": 2.0, "count": 3},
        {"kind": "bulk", "net": "+3V3", "value": "1uF"},
        {"kind": "crystal", "for": "U1", "value": "8MHz",
         "load_caps": "20pF", "nets": ["HSE_IN", "HSE_OUT"]},
        {"kind": "uart", "tx": "UART1_TX", "rx": "UART1_RX",
         "baud": int(params.get("uart_baud") or UART_BAUD)},
        {"kind": "swd", "swdio": "SWDIO", "swclk": "SWCLK"},
        {"kind": "led", "net": "LED_K", "r_ohm": 2_400.0},
        {"kind": "button", "net": "BTN1", "pull": "internal"},
    ]
    supply = {"rails": [{"name": "+3V3", "source": "SWD_3V3",
                         "capacity_ma": 100, "tolerance": "±5%"}]}
    return CircuitDesign(
        template="stm32f103_min_v1",
        parts=list(PARTS),
        nets={k: list(v) for k, v in NETS.items()},
        peripherals=peripherals,
        supply=supply,
        instances={k: dict(v) for k, v in INSTANCES.items()},
        assumptions=assumptions,
        params={"mcu": MCU, "uart_baud": int(params.get("uart_baud") or UART_BAUD),
                "led": "PC13", "button": "PA0"},
        nc_pins=list(NC_PINS),
        uart_links=[{"a": "U1", "b": "J2"}],
    )
