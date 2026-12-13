"""555 astable breathing LED: triangle wave on CAP drives a MOSFET gate.

Topology is the verified one from docs/superpowers/specs/2026-12-10-555-breathing-led-design.md.
The timer node must not draw DC current; the MOSFET gate is the only load.
"""
from __future__ import annotations

from ..errors import UnsupportedRequest
from ..tools import calc
from .base import CircuitDesign, PartReq

# Verified timing parts. These are the only values the catalog holds, so the
# design value and the BOM part number can never disagree.
RA_OHM = 100_000.0
RB_OHM = 1_500_000.0
CT_CHOICES = (100e-9, 1e-6)
# TMR-001 (hardware-knowledge/interfaces/timer/rules.yaml) enforces ±10%.
MAX_REL_ERROR = 0.10


def choose_timer(period_s: float) -> tuple[float, float, float]:
    """Closest verified timing network (RA=100k, RB=1.5M, CT=100nF/1uF)."""
    if period_s <= 0:
        raise UnsupportedRequest("呼吸周期必须为正数")
    ct = min(CT_CHOICES,
             key=lambda c: abs(calc.astable_period(RA_OHM, RB_OHM, c) - period_s))
    actual = calc.astable_period(RA_OHM, RB_OHM, ct)
    if abs(actual - period_s) / period_s > MAX_REL_ERROR:
        raise UnsupportedRequest(
            "当前 555 模板只能覆盖两档相近的呼吸周期："
            "CT=100nF 时约 0.19–0.24s，CT=1uF 时约 1.93–2.36s"
            "（RA=100k, RB=1.5M；TMR-001 要求目标与实际偏差 ≤±10%）；"
            f"{period_s:g}s 超出该范围。"
        )
    return RA_OHM, RB_OHM, ct


def _fmt_ohm(v: float) -> str:
    if v >= 1e6:
        return f"{v/1e6:g}M"
    if v >= 1e3:
        return f"{v/1e3:g}k"
    return f"{v:g}"


def _fmt_cap(f: float) -> str:
    if f >= 1e-6:
        return f"{f/1e-6:g}uF"
    return f"{f/1e-9:g}nF"


def build_ne555(spec_doc: dict) -> CircuitDesign:
    params = (spec_doc.get("design") or {}).get("params") or {}
    led_color = str(params.get("led_color") or "").strip().lower()
    if led_color not in ("", "red", "红色"):
        raise UnsupportedRequest(
            f"当前只有红色 LED 的已验证料号，暂不支持 {led_color} 色。"
            "请改用红色 LED，或等待后续切片补充其他颜色的验证料号。")
    period = float(params.get("period_s", 2.0))
    ra, rb, ct = choose_timer(period)
    c_cont = 100e-9
    c_dec = 100e-9
    c_bulk = 1e-6
    r_rs = 68.0
    r_led = 150.0
    r_cc = 5_100.0

    parts = [
        PartReq("U1", "tlc555_soic8", "ic", "TLC555QDRG4", "timer"),
        PartReq("Q1", "ao3400a_sot23", "mosfet", "AO3400A", "led_driver"),
        PartReq("J1", "usb_c_16p", "connector", "TYPE-C-31-M-12", "usb_sink"),
        PartReq("R1", "res_100k_0805", "resistor", _fmt_ohm(ra), "timer_ra"),
        PartReq("R2", "res_1m5_0805", "resistor", _fmt_ohm(rb), "timer_rb"),
        PartReq("R3", "res_68r_0805", "resistor", _fmt_ohm(r_rs), "source_feedback"),
        PartReq("R4", "res_150r_0805", "resistor", _fmt_ohm(r_led), "led_limit"),
        PartReq("R5", "res_5k1_0805", "resistor", _fmt_ohm(r_cc), "cc1_pulldown"),
        PartReq("R6", "res_5k1_0805", "resistor", _fmt_ohm(r_cc), "cc2_pulldown"),
        PartReq("C1", "cap_1uf_0805" if ct >= 1e-6 else "cap_100nf_0805",
                "cap", _fmt_cap(ct), "timer_ct"),
        PartReq("C2", "cap_100nf_0805", "cap", _fmt_cap(c_cont), "cont_cap"),
        PartReq("C3", "cap_100nf_0805", "cap", _fmt_cap(c_dec), "decoupling"),
        PartReq("C4", "cap_1uf_0805", "cap", _fmt_cap(c_bulk), "bulk"),
        PartReq("D1", "led_red_0805", "led", "red", "breath_led"),
    ]

    nets = {
        "+5V": ["J1.A4B9", "J1.B4A9", "U1.4", "U1.8", "R1.1", "R4.1",
                "C3.2", "C4.2"],
        "GND": ["J1.A1B12", "J1.B1A12", "J1.1", "J1.2", "J1.3", "J1.4",
                "U1.1", "R5.2", "R6.2", "C1.1", "C2.1", "C3.1", "C4.1",
                "R3.2"],
        "CC1": ["J1.A5", "R5.1"],
        "CC2": ["J1.B5", "R6.1"],
        "DIS": ["U1.7", "R1.2", "R2.1"],
        "CAP": ["U1.2", "U1.6", "R2.2", "C1.2", "Q1.1"],
        "CONT": ["U1.5", "C2.2"],
        "Q1S": ["Q1.2", "R3.1"],
        "LED_K": ["Q1.3", "D1.2"],
        "D1A": ["D1.1", "R4.2"],
    }

    instances = {
        "U1": {"kind": "ic", "value": "TLC555QDRG4", "rail": "+5V",
               "current_ma": 3},
        "Q1": {"kind": "mosfet", "value": "AO3400A"},
        "J1": {"kind": "connector", "value": "TYPE-C-31-M-12"},
        "R1": {"kind": "resistor", "value": _fmt_ohm(ra), "value_ohm": ra},
        "R2": {"kind": "resistor", "value": _fmt_ohm(rb), "value_ohm": rb},
        "R3": {"kind": "resistor", "value": _fmt_ohm(r_rs), "value_ohm": r_rs},
        "R4": {"kind": "resistor", "value": _fmt_ohm(r_led), "value_ohm": r_led},
        "R5": {"kind": "resistor", "value": _fmt_ohm(r_cc), "value_ohm": r_cc},
        "R6": {"kind": "resistor", "value": _fmt_ohm(r_cc), "value_ohm": r_cc},
        "C1": {"kind": "cap", "value": _fmt_cap(ct)},
        "C2": {"kind": "cap", "value": _fmt_cap(c_cont)},
        "C3": {"kind": "cap", "value": _fmt_cap(c_dec)},
        "C4": {"kind": "cap", "value": _fmt_cap(c_bulk)},
        "D1": {"kind": "led", "value": "red"},
    }

    peripherals = [
        {"kind": "decoupling", "for": "U1", "value": "100nF",
         "net": "+5V", "distance_mm": 2.0},
        {"kind": "bulk", "net": "+5V", "value": "1uF"},
        {"kind": "timing_rc", "for": "U1", "RA": _fmt_ohm(ra),
         "RB": _fmt_ohm(rb), "CT": _fmt_cap(ct),
         # Target period: TMR-001 recomputes the formula and compares it here.
         "period_s": period,
         "actual_period_s": round(calc.astable_period(ra, rb, ct), 4)},
        {"kind": "led_drive", "led": "D1", "vs": 5.0, "vf": 1.9, "r_ohm": r_led},
    ]

    supply = {"rails": [{"name": "+5V", "source": "USB_VBUS",
                         "capacity_ma": 500, "tolerance": "±5%"}]}
    nc_pins = ["U1.3", "J1.A6", "J1.B6", "J1.A7", "J1.B7",
               "J1.A8", "J1.B8"]
    actual_period = calc.astable_period(ra, rb, ct)
    deviation_pct = abs(actual_period - period) / period * 100.0
    assumptions = list(spec_doc.get("assumptions") or [])
    assumptions.append({
        "id": f"A{len(assumptions)+1}",
        "text": f"定时网络取 RA={_fmt_ohm(ra)}, RB={_fmt_ohm(rb)}, CT={_fmt_cap(ct)}；"
                f"目标 {period:g}s，E24/受控料号近似后 {actual_period:.3f}s"
                f"（偏差 {deviation_pct:.1f}%）",
        "impact": "TMR-001 要求实际周期与目标周期偏差 ≤±10%，"
                  "超差时 interface-check 报错",
        "needs_user": False,
    })
    return CircuitDesign(
        template="ne555_blinker_v1",
        parts=parts,
        nets=nets,
        peripherals=peripherals,
        supply=supply,
        instances=instances,
        assumptions=assumptions,
        params={"period_s": round(calc.astable_period(ra, rb, ct), 4),
                "ra_ohm": ra, "rb_ohm": rb, "ct_f": ct},
        nc_pins=nc_pins,
        timer_nets=["CAP"],
    )
