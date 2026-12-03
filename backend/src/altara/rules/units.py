"""R07 · Conversiones determinísticas, conservando el valor fuente.

Las conversiones las calcula siempre el código con un factor administrado (tabla de
Unidades). La IA puede proponer un factor nuevo, pero solo se aplica cuando una persona
lo aprueba; la tabla de referencia de abajo sirve para verificar esa propuesta.
"""
from __future__ import annotations

from altara import config
from altara.normalize import fmt_number

# Factores exactos o normalizados (destino = origen × factor), para verificar lo que proponga la IA.
REFERENCE: dict[tuple[str, str], float] = {
    ("lb", "kg"): 0.45359237, ("kg", "lb"): 2.20462262, ("oz", "g"): 28.3495231, ("g", "kg"): 0.001,
    ("kg", "g"): 1000, ("mL", "L"): 0.001, ("L", "mL"): 1000, ("gal", "L"): 3.78541178, ("L", "ft³"): 1 / 28.3168466,
    ("ft³", "L"): 28.3168466, ("pulg", "cm"): 2.54, ("cm", "pulg"): 1 / 2.54, ("mm", "cm"): 0.1, ("m", "cm"): 100,
    ("pie", "cm"): 30.48, ("kW", "W"): 1000, ("W", "kW"): 0.001, ("HP", "W"): 745.699872, ("W", "HP"): 1 / 745.699872,
    ("h", "min"): 60, ("min", "h"): 1 / 60, ("s", "min"): 1 / 60, ("ms", "s"): 0.001, ("kHz", "Hz"): 1000,
    ("BTU/h", "W"): 0.29307107, ("mAh", "Ah"): 0.001,
}


def reference_check(src: str, dst: str, factor: float) -> tuple[str, float | None]:
    """«coincide» | «difiere» | «sin_referencia», y el factor de referencia si lo hay."""
    ref = REFERENCE.get((src, dst))
    if ref is None:
        return "sin_referencia", None
    return ("coincide" if abs(factor / ref - 1) <= 0.005 else "difiere"), ref


def table() -> dict[tuple[str, str], float]:
    """Conversiones activas (origen, destino) → factor."""
    return {(c["from"], c["to"]): float(c["factor"]) for c in config.load()["rules"].get("unit_conversions", [])}


def can_convert(src: str, dst: str) -> bool:
    return src == dst or (src, dst) == ("L", "ft³") or (src, dst) in table()


def _round(x: float) -> float:
    return round(x, 1) if abs(x) >= 10 else round(x, 2) if abs(x) >= 0.1 else round(x, 4)


def convert(value: float, src: str, dst: str, liters_per_ft3: float | None = None) -> tuple[float, str] | None:
    """220 lb → kg = (99.8, «220 lb × 0.4536 = 99.8 kg»). None si no hay conversión configurada."""
    if (src, dst) == ("L", "ft³"):
        return liters_to_ft3(value, liters_per_ft3)
    factor = table().get((src, dst))
    if factor is None:
        return None
    out = _round(value * factor)
    return out, f"{fmt_number(value)} {src} × {factor:g} = {fmt_number(out)} {dst}"


def liters_to_ft3(liters: float, factor: float | None = None) -> tuple[float, str]:
    """510 L → (18.0, "510 L ÷ 28.3168 = 18.0 ft³")."""
    factor = factor or config.load()["rules"]["liters_per_ft3"]
    ft3 = round(liters / factor, 1)
    return ft3, f"{liters:g} L ÷ {factor} = {ft3} ft³"
