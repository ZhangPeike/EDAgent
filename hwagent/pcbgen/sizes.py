"""Package -> approximate courtyard size in mil. Conservative, deterministic."""
from __future__ import annotations

_SIZES = {
    "0805": (80, 50),
    "SOT-23-3": (110, 60),
    "SOT-23-6": (110, 70),
    "SOIC-8": (200, 160),
    "SOP-8": (200, 160),
    "ESOP-8": (200, 200),
    "USB-C-SMD": (350, 300),
    "HDR-TH-4P": (400, 120),
    "SW-SMD-4P": (200, 200),
    "LED-SMD-4P": (90, 90),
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
