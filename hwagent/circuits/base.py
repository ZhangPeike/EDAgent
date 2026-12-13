"""Shared dataclasses for circuit templates."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PartReq:
    ref: str
    key: str
    kind: str
    value: str | None = None
    role: str | None = None


@dataclass
class CircuitDesign:
    template: str
    parts: list[PartReq]
    nets: dict[str, list[str]]
    peripherals: list[dict]
    supply: dict
    instances: dict[str, dict]
    assumptions: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    nc_pins: list[str] = field(default_factory=list)
    timer_nets: list[str] = field(default_factory=list)
    uart_links: list[dict] = field(default_factory=list)
    level_pairs: list[dict] = field(default_factory=list)


TEMPLATES: dict = {}


def snap_e24(value: float) -> float:
    """Snap a positive number to the nearest E24 value (1.0 .. 9.1)."""
    import math
    if value <= 0:
        raise ValueError("value must be positive")
    exp = math.floor(math.log10(value))
    base = 10 ** exp
    e24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7,
           3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)
    mant = value / base
    best = min(e24, key=lambda x: abs(x - mant))
    return round(best * base, 4)
