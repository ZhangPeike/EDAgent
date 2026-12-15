"""Package -> courtyard size in mil. Conservative, deterministic.

A courtyard must cover the footprint's real pad extents, not just its body:
the live 555 pads showed 0805 copper spanning ~134x55 mil and SOIC-8 ~173x276.
Using body-sized boxes left foreign pads overlapping between neighbouring
parts, which makes a placement unroutable (the A* router cannot seed and the
editor autorouter seals the pads). Each value below is the live pad extent
plus copper clearance on every side.
"""
from __future__ import annotations

_SIZES = {
    "0805": (150, 75),
    "SOT-23-3": (140, 120),
    "SOT-23-6": (140, 120),
    "SOIC-8": (210, 300),
    "SOP-8": (210, 300),
    "ESOP-8": (210, 300),
    "USB-C-SMD": (420, 290),
    "HDR-TH-4P": (440, 140),
    # Live pads at x=342.4/578.7 about centre 460.6 -> +/-118 mil plus pad
    # width; 220 under-sized the footprint and pushed the right pads into the
    # board outline when edge-anchored.
    "SW-SMD-4P": (300, 220),
    "LED-SMD-4P": (140, 80),
    # LQFP-48 (7x7 mm body, 0.5 mm pitch): conservative courtyard.
    "LQFP-48": (420, 420),
    "LQFP48": (420, 420),
    # 3225 crystal (3.2x2.5 mm).
    "XTAL-SMD-3225": (160, 140),
    "SMD-3225": (160, 140),
    "3225": (160, 140),
}


def package_size_mil(package: str) -> tuple[float, float]:
    pkg = str(package or "")
    up = pkg.upper()
    for key in sorted(_SIZES, key=len, reverse=True):
        if up.startswith(key.upper()):
            return _SIZES[key]
    if "SOIC-8" in up or "SOP-8" in up:
        return _SIZES["SOIC-8"]
    if up.startswith("HDR"):
        return _SIZES["HDR-TH-4P"]
    if up.startswith("LED"):
        return _SIZES["LED-SMD-4P"]
    return (120, 120)
