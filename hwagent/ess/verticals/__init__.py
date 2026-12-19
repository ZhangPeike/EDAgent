"""Industry sample templates (design §6.6) — demo-level skeletons.

The templates integrate existing stacks (PX4/ArduPilot, ROS2/TROS/Nav2) and do
NOT implement attitude-control or autonomous-driving algorithms themselves.
"""
from __future__ import annotations

from . import drone_fc, ugv_av

TEMPLATES = {"drone-fc": drone_fc, "ugv-av": ugv_av}


def build(template: str) -> dict[str, str]:
    if template not in TEMPLATES:
        raise KeyError(f"unknown vertical template: {template}")
    return TEMPLATES[template].files()
