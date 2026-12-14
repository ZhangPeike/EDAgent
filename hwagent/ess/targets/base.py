"""Target adapter protocol and shared value types."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


class TargetError(Exception):
    """A target adapter could not satisfy a silicon requirement."""


@dataclass(frozen=True)
class ClockSolution:
    source: str
    sysclk_hz: int
    ahb_hz: int
    apb1_hz: int
    apb2_hz: int
    pll: dict = field(default_factory=dict)
    flash_wait_states: int = 0
    bus_prescalers: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "sources": {"hse": {"hz": self.pll.get("input_hz", 0)}},
            "sysclk": {"hz": self.sysclk_hz,
                       "display": f"{self.sysclk_hz // 1_000_000}MHz",
                       "source": self.source,
                       "pll": dict(self.pll)},
            "buses": {
                "AHB": {"hz": self.ahb_hz, "prescaler": self.bus_prescalers.get("AHB", 1)},
                "APB1": {"hz": self.apb1_hz, "prescaler": self.bus_prescalers.get("APB1", 1)},
                "APB2": {"hz": self.apb2_hz, "prescaler": self.bus_prescalers.get("APB2", 1)},
            },
            "flash_wait_states": self.flash_wait_states,
        }


@runtime_checkable
class TargetAdapter(Protocol):
    name: str

    def solve_clock(self, facts: dict, target_hz: int) -> ClockSolution: ...
    def pin_function(self, facts: dict, pin_no: str, signal: str) -> dict | None: ...
    def dma_for(self, facts: dict, peripheral: str) -> dict | None: ...
    def irq_vector(self, facts: dict, name: str) -> int | None: ...
    def memory_regions(self, facts: dict, profile: str) -> dict: ...
