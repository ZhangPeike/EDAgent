"""ESS: embedded software stack generation (design §6).

The board model is the sole fact source. Everything in this package is
deterministic: silicon.yaml and firmware/ are written by code, never by a model.
"""
from __future__ import annotations

__all__ = ["spec", "silicon"]
