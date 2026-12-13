"""Deterministic calculators. Every numeric claim in a rule goes through here.

Formulas carry their source:
- 555 astable: T = ln(2)*(RA + 2*RB)*C  (TLC555 datasheet)
- TP4056 charge current: I = 1200 / R_PROG  (A, R in ohm)  (~1200mV/R)
- LED current: I = (Vs - Vf) / R
"""
from __future__ import annotations

import math

LN2 = math.log(2.0)


def astable_period(ra_ohm: float, rb_ohm: float, c_f: float) -> float:
    """555 astable period in seconds: T = ln(2)*(RA+2RB)*C."""
    return LN2 * (ra_ohm + 2.0 * rb_ohm) * c_f


def astable_duty(ra_ohm: float, rb_ohm: float) -> float:
    """555 astable high-time duty: (RA+RB)/(RA+2RB)."""
    return (ra_ohm + rb_ohm) / (ra_ohm + 2.0 * rb_ohm)


def charger_current_a(r_prog_ohm: float) -> float:
    """TP4056 charge current (A): I = 1200 / R_PROG."""
    if r_prog_ohm <= 0:
        raise ValueError("R_PROG must be positive")
    return 1200.0 / r_prog_ohm


def led_current_a(vs: float, vf: float, r_ohm: float) -> float:
    """LED branch current (A): I = (Vs - Vf) / R."""
    if r_ohm <= 0:
        raise ValueError("R must be positive")
    return max(0.0, (vs - vf) / r_ohm)


def derating_ok(rated: float, load: float, margin: float = 0.3) -> bool:
    """True if rated current >= (1+margin) * load."""
    return rated >= (1.0 + margin) * load


def period_ok(measured_s: float, expected_s: float, tol: float = 0.10) -> bool:
    if expected_s <= 0:
        return False
    return abs(measured_s - expected_s) / expected_s <= tol
