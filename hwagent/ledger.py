"""Constraint ledger (design §5.1): load + validate."""
from __future__ import annotations

from pathlib import Path

from .knowledge.loader import detect_kind, load_file, validate_doc


def load_ledger(path: str | Path) -> dict:
    doc = load_file(path)
    if detect_kind(doc) != "ledger":
        doc = {"constraints": doc.get("constraints", doc if isinstance(doc, list) else [])}
    doc.setdefault("constraints", [])
    return doc


def validate_ledger(doc: dict) -> bool:
    return validate_doc(doc, "ledger")


def locked_constraints(doc: dict) -> list:
    return [c for c in doc.get("constraints", []) if c.get("locked")]
