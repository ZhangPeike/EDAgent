"""Deterministic prompt -> requirements spec for the supported circuits.

No network, no model. Every default becomes an explicit assumption.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from ..errors import UnsupportedRequest
from .schema import SUPPORTED_CIRCUITS


def _num(pattern: str, text: str, default=None, cast=float):
    m = re.search(pattern, text, re.I)
    return cast(m.group(1)) if m else default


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
        r"(?:呼吸周期|呼吸|周期)\s*(?:为|是|约|:)?\s*(\d+(?:\.\d+)?)\s*(?:秒|s)",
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
    return w, h, c, assumptions


def _plan_555(prompt: str) -> dict:
    w, h, c, assumptions = _common(prompt, (30, 20), 10.0)
    period = _period(prompt, 2.0)
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}",
        f"呼吸周期按 {period:g}s 设计（RA=100k, RB=1.5M, CT=1uF 的 E24 近似）",
        "周期由 555 无稳态公式计算，偏差 >10% 时规则检查会报错"))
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
                   "params": {"period_s": period, "led_color": "red"}},
        "assumptions": assumptions,
        "provenance": {"planner": "rules_fallback", "confidence": "deterministic",
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
    }


def _plan_ch340n(prompt: str) -> dict:
    w, h, c, assumptions = _common(prompt, (40, 25), 15.0)
    assumptions.append(_assumption(
        f"A{len(assumptions)+1}", "UART 电平按 5V TTL 设计（CH340N 由 USB 5V 供电）",
        "若目标 MCU 为 3.3V，需要串联电阻或电平转换；interface-check 会按 level_pairs 检查"))
    indicators = []
    if "电源" in prompt or "PWR" in prompt.upper():
        indicators.append("power")
    if "TX" in prompt.upper() or "TX/RX" in prompt.upper():
        indicators.extend(["tx", "rx"])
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
                   "params": {"indicators": indicators or ["power", "tx", "rx"]}},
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
    raise UnsupportedRequest(
        "不支持的需求：当前可确定性生成 "
        + " / ".join(SUPPORTED_CIRCUITS)
        + "。可替代路径：把需求改写为 555 呼吸灯或 CH340N USB 转串口，"
          "或在 Slice 2B 后用模板扩展。"
    )
