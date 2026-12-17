"""Verification-record discipline.

A post-fabrication verification record must never claim a pass it did not run.
This is the same rule as ``verify/loop.py``: "never report a check as passed
when it was not executed".

Rules enforced here (beyond the JSON schema):
  * ``status == "not_run"``  =>  ``result`` must be ``"not_run"`` (never pass/fail)
  * ``result == "pass"``     =>  ``status == "run"`` and evidence must be
    executable (datasheet-backed / application-note-backed / verified-by-build)
"""
from __future__ import annotations

from .loader import EXECUTABLE_EVIDENCE, SchemaError

_REQUIRED_ITEM_FIELDS = ("stage", "item", "method", "result", "status")


def validate_record(doc: dict) -> list[str]:
    """Return a list of discipline errors; empty list means the record is honest."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["record is not a mapping"]

    items = doc.get("verification")
    if not isinstance(items, list):
        return ["verification must be a list"]

    for i, item in enumerate(items):
        where = f"verification[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: not a mapping")
            continue
        for f in _REQUIRED_ITEM_FIELDS:
            if f not in item:
                errors.append(f"{where}: missing '{f}'")

        status = item.get("status")
        result = item.get("result")
        evidence = item.get("evidence")

        if status == "not_run" and result != "not_run":
            errors.append(f"{where}: status=not_run but result={result!r} (must be not_run)")
        if result == "pass":
            if status != "run":
                errors.append(f"{where}: result=pass but status={status!r}")
            if evidence not in EXECUTABLE_EVIDENCE:
                errors.append(
                    f"{where}: result=pass needs executable evidence, got {evidence!r}")
        if result == "fail" and status != "run":
            errors.append(f"{where}: result=fail but status={status!r}")

    return errors


def assert_valid_record(doc: dict) -> None:
    errors = validate_record(doc)
    if errors:
        raise SchemaError("; ".join(errors))
