"""Target adapters (design §6.1)."""
from __future__ import annotations

from .base import ClockSolution, TargetError
from .stm32 import Stm32Target
from .esp32 import Esp32Target
from .zephyr import ZephyrTarget

_REGISTRY = {"stm32": Stm32Target, "esp32": Esp32Target, "zephyr": ZephyrTarget}


def get_target(family: str):
    key = (family or "").lower()
    if key not in _REGISTRY:
        raise TargetError(f"不支持的目标适配器: {family!r}")
    return _REGISTRY[key]()


__all__ = ["ClockSolution", "TargetError", "Stm32Target", "Esp32Target", "ZephyrTarget", "get_target"]
