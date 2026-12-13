"""Deterministic circuit templates (no model, no free-form code)."""
from .base import CircuitDesign, PartReq, TEMPLATES
from .ne555 import build_ne555
from .ch340n import build_ch340n

TEMPLATES.update({
    "ne555_blinker_v1": build_ne555,
    "ch340n_usb_uart_v1": build_ch340n,
})


def build(name: str, spec_doc: dict) -> CircuitDesign:
    if name not in TEMPLATES:
        raise KeyError(f"unknown circuit template: {name}")
    return TEMPLATES[name](spec_doc)
