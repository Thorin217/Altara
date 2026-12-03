"""R08 · Mercado nominal 110–120 V. Un rango que no se cruza con el del mercado → VOLTAJE_INCOMPATIBLE."""
from __future__ import annotations

import re

from altara import config

_RX = re.compile(r"(\d{2,3})(?:\s*[-–/]\s*(\d{2,3}))?\s*V", re.IGNORECASE)


def parse_range(text: str) -> tuple[int, int] | None:
    m = _RX.search(text or "")
    if not m:
        return None
    lo = int(m.group(1))
    hi = int(m.group(2) or lo)
    return (min(lo, hi), max(lo, hi))


def is_compatible(text: str) -> bool | None:
    """True/False si se pudo leer el voltaje; None si no hay dato (eso lo decide R05)."""
    rng = parse_range(text)
    if rng is None:
        return None
    market = config.load()["rules"]["market_voltage"]
    return rng[0] <= market["max"] and rng[1] >= market["min"]


def is_compatible_range(text: str, v_min: float, v_max: float) -> bool | None:
    """Como is_compatible, con el rango del mercado que fijó el administrador."""
    rng = parse_range(text)
    if rng is None:
        return None
    return rng[0] <= v_max and rng[1] >= v_min
