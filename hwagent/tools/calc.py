"""Deterministic calculators. Every numeric claim in a rule goes through here.

Formulas carry their source:
- 555 astable: T = ln(2)*(RA + 2*RB)*C  (TLC555 datasheet)
- TP4056 charge current: I = 1200 / R_PROG  (A, R in ohm)  (~1200mV/R)
- LED current: I = (Vs - Vf) / R
- Microstrip/stripline impedance: IPC-2141A (Analog Devices MT-094 Eq.3/Eq.7)
- Propagation delay / critical length: MT-094 (tr = 0.35/fmax, 2 inch/ns rule)
"""
from __future__ import annotations

import math

LN2 = math.log(2.0)

C0 = 299.792458  # mm/ns, speed of light in vacuum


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


# --- high-speed / signal integrity (IPC-2141A, Analog Devices MT-094) ------
# All geometry inputs share one unit (mm or mils); impedance is unit-free.
# IPC-2141A is a first-order approximation, accurate between ~50 and 100 ohm.

def microstrip_z0(er: float, h: float, w: float, t: float = 0.0) -> float:
    """Microstrip characteristic impedance (ohm).

    IPC-2141A: Z0 = 87/sqrt(er+1.41) * ln[5.98*H/(0.8W+T)]
    Source: Analog Devices MT-094 Eq.3 (mils).  h = dielectric height above
    the reference plane, w = trace width, t = copper thickness.
    """
    if h <= 0 or w <= 0 or er <= 0:
        raise ValueError("er, h, w must be positive")
    denom = 0.8 * w + t
    if denom <= 0:
        raise ValueError("0.8W+T must be positive")
    return 87.0 / math.sqrt(er + 1.41) * math.log(5.98 * h / denom)


def stripline_z0(er: float, b: float, w: float, t: float = 0.0) -> float:
    """Symmetric stripline characteristic impedance (ohm).

    IPC-2141A: Z0 = 60/sqrt(er) * ln[1.9B/(0.8W+T)]
    Source: Analog Devices MT-094 Eq.7 (mils).  b = spacing between the two
    reference planes, w = trace width, t = copper thickness.
    """
    if b <= 0 or w <= 0 or er <= 0:
        raise ValueError("er, b, w must be positive")
    denom = 0.8 * w + t
    if denom <= 0:
        raise ValueError("0.8W+T must be positive")
    return 60.0 / math.sqrt(er) * math.log(1.9 * b / denom)


def effective_er_microstrip(er: float, w: float, h: float) -> float:
    """Microstrip effective dielectric constant (Hammerstad, w/h <= 1 form).

    e_eff = (er+1)/2 + (er-1)/2 / sqrt(1 + 12h/w)
    Source: Wikipedia "Microstrip"; MT-094.  For w/h > 1 the same form is
    used with w/h in place of h/w (Hammerstad-Jensen).
    """
    if w <= 0 or h <= 0 or er <= 0:
        raise ValueError("er, w, h must be positive")
    ratio = w / h if w / h <= 1.0 else h / w
    return (er + 1.0) / 2.0 + (er - 1.0) / 2.0 / math.sqrt(1.0 + 12.0 * ratio)


def prop_delay_ps_per_mm(er: float, topology: str = "microstrip",
                         w: float | None = None, h: float | None = None) -> float:
    """Propagation delay in ps/mm: sqrt(e_eff)/c * 1000, c = 299.79 mm/ns.

    Microstrip needs geometry (w, h) for e_eff; falls back to stripline
    (e_eff = er) when they are not supplied.
    """
    topology = topology.lower()
    if topology == "stripline":
        e_eff = er
    elif topology == "microstrip" and w and h:
        e_eff = effective_er_microstrip(er, w, h)
    else:
        e_eff = er
    return 1000.0 * math.sqrt(e_eff) / C0


def skew_mm_from_ps(ps: float, er: float, topology: str = "microstrip",
                    w: float | None = None, h: float | None = None) -> float:
    """Length delta (mm) corresponding to a skew (ps): dL = dt / v."""
    return ps / prop_delay_ps_per_mm(er, topology, w, h)


def fmax_from_tr_ps(tr_ps: float) -> float:
    """Maximum frequency content (Hz) from rise time (ps): fmax = 0.35/tr."""
    if tr_ps <= 0:
        raise ValueError("rise time must be positive")
    return 0.35 / (tr_ps * 1e-12)


def needs_termination(length_mm: float, tr_ps: float, er: float = 4.0,
                      topology: str = "microstrip",
                      w: float | None = None, h: float | None = None) -> bool:
    """True when a net must be treated as a transmission line and terminated.

    MT-094: terminate when one-way propagation delay >= half the rise time.
    """
    delay_ps = length_mm * prop_delay_ps_per_mm(er, topology, w, h)
    return delay_ps >= tr_ps / 2.0


def source_series_r(z0_ohm: float, r_driver_ohm: float) -> float:
    """Source (series) termination resistor: R = Z0 - Rdriver (MT-097)."""
    return z0_ohm - r_driver_ohm
