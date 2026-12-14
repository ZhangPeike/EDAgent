"""Deterministic prompt -> requirements spec for the supported circuits.

No network, no model. Every default becomes an explicit assumption.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from ..errors import UnsupportedRequest
from .schema import SUPPORTED_CIRCUITS

# Envelope this slice can generate deterministically: a 5V USB supply only.
SUPPORTED_V_MIN = 4.75
SUPPORTED_V_MAX = 5.25
_NON_USB_SOURCE_HINTS = ("电池", "锂电", "AA", "AAA")


def _unsupported_supply(supported: str) -> UnsupportedRequest:
    return UnsupportedRequest(
        f"当前只支持 5V USB 供电的 {supported}。"
        "可替代路径：改成 5V USB 供电；或等待后续切片的 12/24V 工业控制器模板。"
    )


def _supply_guard(prompt: str, supported: str) -> bool:
    """Reject explicit non-5V / non-USB supplies.

    Returns True when the supply was not fully specified (5V + USB), so the
    caller must record the 5V USB default as an explicit assumption.
    """
    upper = prompt.upper()
    volts = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*V", prompt, re.I)]
    if any(v < SUPPORTED_V_MIN or v > SUPPORTED_V_MAX for v in volts):
        raise _unsupported_supply(supported)
    explicit_5v = any(abs(v - 5.0) < 1e-9 for v in volts)
    explicit_usb = "USB" in upper
    non_usb = any(k in prompt for k in _NON_USB_SOURCE_HINTS) or any(
        k in upper for k in ("12V", "24V", "9V", "3.3V"))
    # A battery/other source is only acceptable when the user pinned both 5V and
    # USB; mixed prompts (e.g. 5V + 12V) are already rejected by the voltage check.
    if non_usb and not (explicit_5v and explicit_usb):
        raise _unsupported_supply(supported)
    return not (explicit_5v and explicit_usb)


def _dims(text: str, default: tuple[int, int]) -> tuple[int, int, bool]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)\s*mm", text, re.I)
    if m:
        return int(float(m.group(1))), int(float(m.group(2))), False
    return default[0], default[1], True


def _cost(text: str, default: float) -> tuple[float, bool]:
    m = re.search(r"(?:成本|价格|预算)?[^0-9]{0,8}(\d+(?:\.\d+)?)\s*(?:元|块)", text)
    if m:
        return float(m.group(1)), False
    return default, True


def _period(text: str, default: float) -> float:
    # Accept both "呼吸周期 3 秒" and "3 秒一个呼吸/周期" word orders.
    m = re.search(
        r"(?:呼吸周期|呼吸|周期)\s*(?:为|是|约|[:：])?\s*(\d+(?:\.\d+)?)\s*(?:秒|s)",
        text, re.I,
    )
    if not m:
        m = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:秒|s)\s*(?:一个|的)?\s*(?:呼吸|周期)",
            text, re.I,
        )
    return float(m.group(1)) if m else default


def _assumption(aid: str, text: str, impact: str) -> dict:
    return {"id": aid, "text": text, "impact": impact, "needs_user": True}


def _common(prompt: str, dims: tuple[int, int], cost: float):
    w, h, d_default = _dims(prompt, dims)
    c, c_default = _cost(prompt, cost)
    assumptions = []
    if d_default:
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}", f"未给出板框尺寸，默认 {w}x{h}mm",
            "板框大小影响布局与成本；可在 revise 中修改，但锁定后需解锁"))
    if c_default:
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}", f"未给出成本上限，默认 {c:.0f} 元",
            "成本上限用于 BOM 门槛；价格字段为估算值时会在报告中标注"))
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}", "未指定工作温度，按 0..40°C 室内原型评估",
        "环境温度影响器件等级选择；本切片不选工业级料"))
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}", "未指定 PCB 层数，默认 2 层",
        "层数影响布线难度与成本；本切片固定 2 层原型板"))
    return w, h, c, assumptions


_LED_COLORS = (
    ("红", "red"), ("red", "red"),
    ("绿", "green"), ("green", "green"),
    ("蓝", "blue"), ("blue", "blue"),
    ("黄", "yellow"), ("yellow", "yellow"),
    ("白", "white"), ("white", "white"),
)


def _led_color(text: str) -> str | None:
    lower = text.lower()
    for token, color in _LED_COLORS:
        if token in lower:
            return color
    return None


def _plan_555(prompt: str) -> dict:
    needs_supply_assumption = _supply_guard(prompt, "555 呼吸灯")
    w, h, c, assumptions = _common(prompt, (30, 20), 10.0)
    if needs_supply_assumption:
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}",
            "未指定供电，按 5V USB（4.75-5.25V）处理",
            "若实际供电不是 5V USB，器件与接口选型需重新评估；请补充供电条件后重新生成"))
    period = _period(prompt, 2.0)
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}",
        f"呼吸周期按 {period:g}s 设计（RA=100k, RB=1.5M, CT=1uF 的 E24 近似）",
        "周期由 555 无稳态公式计算，偏差 >10% 时规则检查会报错"))
    led_color = _led_color(prompt)
    if led_color is None:
        led_color = "red"
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}",
            "未指定 LED 颜色，默认红色",
            "颜色影响 BOM 中 LED 型号与正向压降"))
    return {
        "schema_version": 1,
        "kind": "spec",
        "spec": {
            "input": {"vin_nominal_v": 5.0, "source": "USB", "range": "4.75-5.25V"},
            "loads": [{"name": "LED_BREATH", "rail": "+5V", "current_ma": 20}],
            "interfaces": [{"kind": "usb", "connector": "USB-C", "role": "sink"}],
            "environment": {"temp_c": "0..40", "indoor": True},
            "dimensions": {"max_mm": [w, h], "layers": 2},
            "cost": {"cny_max": c},
            "certification": [],
            "mounting": {"holes": []},
            "lifecycle": {"target": "prototype", "years": 2},
        },
        "design": {"circuit": "ne555_blinker_v1",
                   "params": {"period_s": period, "led_color": led_color}},
        "assumptions": assumptions,
        "provenance": {"planner": "rules_fallback", "confidence": "deterministic",
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def _plan_ch340n(prompt: str) -> dict:
    needs_supply_assumption = _supply_guard(prompt, "CH340N 转串口")
    w, h, c, assumptions = _common(prompt, (40, 25), 15.0)
    if needs_supply_assumption:
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}",
            "未指定供电，按 5V USB（4.75-5.25V）处理",
            "若实际供电不是 5V USB，器件与接口选型需重新评估；请补充供电条件后重新生成"))
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}", "UART 电平按 5V TTL 设计（CH340N 由 USB 5V 供电）",
        "若目标 MCU 为 3.3V，需要串联电阻或电平转换；interface-check 会按 level_pairs 检查"))
    indicators = []
    if "电源" in prompt or "PWR" in prompt.upper():
        indicators.append("power")
    if "TX" in prompt.upper():
        indicators.extend(["tx", "rx"])
    if not indicators:
        indicators = ["power", "tx", "rx"]
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}",
            "未指定指示灯，默认包含电源、TX、RX 指示灯",
            "指示灯数量影响 BOM 与面板丝印；可在 revise 中调整"))
    return {
        "schema_version": 1,
        "kind": "spec",
        "spec": {
            "input": {"vin_nominal_v": 5.0, "source": "USB", "range": "4.75-5.25V"},
            "loads": [
                {"name": "UART_BRIDGE", "rail": "+5V", "current_ma": 12},
                {"name": "INDICATORS", "rail": "+5V", "current_ma": 4},
            ],
            "interfaces": [
                {"kind": "usb", "connector": "USB-C", "role": "device"},
                {"kind": "uart", "connector": "1x4-2.54", "logic_v": 5.0},
            ],
            "environment": {"temp_c": "0..40", "indoor": True},
            "dimensions": {"max_mm": [w, h], "layers": 2},
            "cost": {"cny_max": c},
            "certification": [],
            "mounting": {"holes": []},
            "lifecycle": {"target": "prototype", "years": 2},
        },
        "design": {"circuit": "ch340n_usb_uart_v1",
                   "params": {"indicators": indicators}},
        "assumptions": assumptions,
        "provenance": {"planner": "rules_fallback", "confidence": "deterministic",
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def _plan_stm32f103(prompt: str) -> dict:
    # 该最小系统由 SWD 排针提供 3.3V，板上没有 LDO；显式其他电源直接拒绝。
    volts = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*V", prompt, re.I)]
    bad = [v for v in volts if abs(v - 3.3) > 0.2]
    if bad or any(k in prompt for k in ("电池", "锂电", "AA", "AAA")):
        raise UnsupportedRequest(
            "当前 STM32 最小系统模板只支持 SWD 排针供电的 3.3V（3.135-3.465V），"
            "板上无 LDO。可替代路径：改为 3.3V SWD 供电，或等待后续切片增加 5V/12V 电源模板。")
    w, h, c, assumptions = _common(prompt, (55, 40), 30.0)
    if not any(abs(v - 3.3) < 0.2 for v in volts):
        assumptions.append(_assumption(
            f"A{len(assumptions)+1}",
            "未指定供电，按 SWD 排针 3.3V（3.135-3.465V）处理",
            "外部调试器必须提供 3.3V；否则需增加电源电路后重新生成"))
    baud_m = re.search(r"(\d{4,6})\s*(?:波特|baud|bps)", prompt, re.I)
    baud = int(baud_m.group(1)) if baud_m else 115200
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}",
        f"UART 日志波特率按 {baud} 设计",
        "波特率影响 USART1 BRR 生成值；变更后需重新生成固件"))
    return {
        "schema_version": 1,
        "kind": "spec",
        "spec": {
            "input": {"vin_nominal_v": 3.3, "source": "SWD_3V3",
                      "range": "3.135-3.465V"},
            "loads": [
                {"name": "MCU", "rail": "+3V3", "current_ma": 30},
                {"name": "LED", "rail": "+3V3", "current_ma": 2},
            ],
            "interfaces": [
                {"kind": "uart", "connector": "1x4-2.54", "logic_v": 3.3},
                {"kind": "swd", "connector": "1x4-2.54"},
            ],
            "environment": {"temp_c": "0..40", "indoor": True},
            "dimensions": {"max_mm": [w, h], "layers": 2},
            "cost": {"cny_max": c},
            "certification": [],
            "mounting": {"holes": []},
            "lifecycle": {"target": "prototype", "years": 2},
        },
        "design": {"circuit": "stm32f103_min_v1",
                   "params": {"mcu": "STM32F103C8T6", "uart_baud": baud,
                              "led": "PC13", "button": "PA0"}},
        "assumptions": assumptions,
        "provenance": {"planner": "rules_fallback", "confidence": "deterministic",
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def plan(prompt: str) -> dict:
    text = prompt.lower()
    if "555" in text or "呼吸灯" in text:
        return _plan_555(prompt)
    if "ch340" in text or "转串口" in text or "usb 转串口" in text:
        return _plan_ch340n(prompt)
    if "stm32" in text and ("最小系统" in prompt or "mcu" in text):
        return _plan_stm32f103(prompt)
    raise UnsupportedRequest(
        "不支持的需求：当前可确定性生成 "
        + " / ".join(SUPPORTED_CIRCUITS)
        + "。可替代路径：把需求改写为 555 呼吸灯、CH340N USB 转串口或 STM32F103 最小系统。"
    )
