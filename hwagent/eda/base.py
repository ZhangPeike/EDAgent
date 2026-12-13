"""Adapter contract shared by tests and the lceda implementation."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..errors import HwagentError

MIL_PER_MM = 39.37007874015748


def mm_to_mil(mm: float) -> float:
    return float(mm) * MIL_PER_MM


def mil_to_mm(mil: float) -> float:
    return float(mil) / MIL_PER_MM


class EdaError(HwagentError):
    """Editor CLI failure -> exit code 1."""


@dataclass
class EdaCheckResult:
    name: str
    passed: bool | None
    details: list[dict] = field(default_factory=list)

    def status(self) -> str:
        if self.passed is None:
            return "unverified"
        return "pass" if self.passed else "fail"


class EdaAdapter(Protocol):
    available: bool

    def open(self, eprj3: str | Path) -> str: ...
    def open_bare(self) -> str: ...
    def close(self, session: str) -> None: ...
    def invoke(self, session: str, js: str, timeout_ms: int = 120000) -> Any: ...
    def format_validate(self, path: str | Path) -> dict: ...
