"""Planner orchestration: LLM proposal first, deterministic fallback always."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..config import Config
from . import llm, rules_fallback
from .schema import validate_requirements


@dataclass
class PlanOutcome:
    doc: dict
    source: str
    audit: list[dict] = field(default_factory=list)


def plan(prompt: str, cfg: Config, catalog_keys=None, rules=None) -> PlanOutcome:
    audit: list[dict] = []
    if cfg.llm_enabled:
        try:
            doc = llm.propose(prompt, cfg, catalog_keys=catalog_keys, rules=rules)
            audit.append({"event": "llm_accepted", "model": cfg.model})
            return PlanOutcome(doc=doc, source="llm", audit=audit)
        except Exception as e:  # noqa: BLE001 - degrade, never fabricate
            audit.append({"event": "llm_failed", "model": cfg.model,
                          "error": str(e)[:300]})
    doc = rules_fallback.plan(prompt)
    validate_requirements(doc)
    audit.append({"event": "rules_fallback"})
    return PlanOutcome(doc=doc, source="rules_fallback", audit=audit)
