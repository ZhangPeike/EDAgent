"""Optional OpenAI-compatible planner. Output is a proposal, never state."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..config import Config
from ..errors import HwagentError
from .schema import validate_requirements

SYSTEM_PROMPT = """你是硬件需求规划器。只输出 JSON，不输出解释、代码或 Markdown。
必须满足：
1. 输出一个 requirements 文档，包含 9 类 spec 字段、design.circuit（只能是 ne555_blinker_v1 或 ch340n_usb_uart_v1）。
2. 不知道的值写入 assumptions（id/text/impact/needs_user），不要编造。
3. 不得输出任何 LCSC 料号；选型由确定性代码完成。
4. 数值必须可由确定性公式复核；无法复核的数值不要输出。
"""


class PlannerUnavailable(HwagentError):
    """LLM proposal could not be validated; caller must fall back."""


def _post_json(cfg: Config, payload: dict, timeout: float = 60.0) -> dict:
    url = cfg.base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {cfg.api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise RuntimeError(f"LLM request failed: {e}") from e
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"LLM response shape invalid: {e}") from e
    if not isinstance(content, str):
        return content
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"LLM content is not JSON: {e}") from e


# Downstream slice-2A templates (555 / CH340N) can only build a 5V USB design.
SUPPORTED_VIN_MIN = 4.75
SUPPORTED_VIN_MAX = 5.25


def _enforce_supply_envelope(doc) -> None:
    """Reject proposals that the deterministic templates would silently misread."""
    spec_input = (doc.get("spec") or {}).get("input") or {}
    raw_vin = spec_input.get("vin_nominal_v")
    try:
        vin = float(raw_vin)
    except (TypeError, ValueError):
        raise ValueError(f"缺少或非法的输入电压 vin_nominal_v={raw_vin!r}，只支持 5V USB 供电") from None
    if vin < SUPPORTED_VIN_MIN or vin > SUPPORTED_VIN_MAX:
        raise ValueError(
            f"不支持的输入电压 {vin:g}V，当前只支持 5V USB 供电（"
            f"{SUPPORTED_VIN_MIN}-{SUPPORTED_VIN_MAX}V）"
        )
    source = str(spec_input.get("source", ""))
    if "usb" not in source.lower():
        raise ValueError(f"不支持的供电来源 {source!r}，当前只支持 USB 供电")


def _lcsc_refs(doc) -> list[str]:
    found: list[str] = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "lcsc" and isinstance(v, str):
                    found.append(v)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(doc)
    return found


def propose(prompt: str, cfg: Config, catalog_lcsc=None, rules=None) -> dict:
    known = sorted(catalog_lcsc or [])
    rule_ids = [r.get("id") for r in (rules or []) if r.get("id")]
    user = json.dumps({
        "prompt": prompt,
        "allowed_circuits": ["ne555_blinker_v1", "ch340n_usb_uart_v1"],
        "known_rule_ids": rule_ids,
        "known_lcsc": known,
    }, ensure_ascii=False)
    payload = {
        "model": cfg.model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": user}],
    }
    errors: list[str] = []
    for _ in range(2):
        try:
            doc = _post_json(cfg, payload)
            validate_requirements(doc)
            _enforce_supply_envelope(doc)
            for lcsc in _lcsc_refs(doc):
                if catalog_lcsc is not None and lcsc not in catalog_lcsc:
                    raise ValueError(f"未核验的 LCSC 料号: {lcsc}")
            return doc
        except Exception as e:  # noqa: BLE001 - collect and retry
            errors.append(str(e))
    raise PlannerUnavailable("LLM 提案未通过校验: " + " | ".join(errors[-2:]))
