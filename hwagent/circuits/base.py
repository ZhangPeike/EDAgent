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
