"""Interpretación determinística de valores de las fuentes (sin IA).

Convierte el texto de una fuente ("7 h + 21 h estuche", "3840 x 2160", "220-240 V", "Sí")
en un valor tipado según la plantilla del atributo, y produce una clave de comparación
para detectar si dos fuentes dicen lo mismo ("4K" ≡ "3840 x 2160").
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Optional

from altara import config
from altara.templates import AttributeSpec

NUM = r"(\d+(?:[.,]\d+)?)"


def fold(text: str) -> str:
    """minúsculas, sin tildes, espacios simples, coma decimal → punto."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"(?<=\d),(?=\d)", ".", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def to_number(raw: str) -> float:
    return float(raw.replace(",", "."))


def fmt_number(x: float) -> str:
    return f"{x:g}" if x != int(x) else str(int(x))


_unit_cache: tuple[Any, list[tuple[str, str]], "re.Pattern[str] | None"] = (None, [], None)


def _units() -> list[tuple[str, str]]:
    """[(sinónimo plegado, unidad canónica)] del más largo al más corto. Se recalcula si cambian las
    unidades administradas (config.load() devuelve otro objeto al cambiar la superposición)."""
    global _unit_cache
    cfg = config.load()
    if _unit_cache[0] is not cfg:
        syn = cfg["extraction"]["unit_synonyms"]
        pairs = sorted({(fold(s), unit) for unit, words in syn.items() for s in [unit, *words] if fold(s)},
                       key=lambda p: len(p[0]), reverse=True)
        _unit_cache = (cfg, pairs, None)
    return _unit_cache[1]


def known_units() -> list[str]:
    return list(dict.fromkeys(u for _, u in _units()))


def canon_unit(token: str | None) -> Optional[str]:
    if not token:
        return None
    t = fold(token).rstrip(".")
    for word, unit in _units():
        if t == word:
            return unit
    return None


def unit_pattern() -> str:
    words = sorted({re.escape(w) for w, _ in _units()}, key=len, reverse=True)
    return r"(" + "|".join(words) + r")(?![a-z0-9])"


def _qty_rx() -> "re.Pattern[str]":
    global _unit_cache
    _units()
    if _unit_cache[2] is None:
        _unit_cache = (_unit_cache[0], _unit_cache[1], re.compile(NUM + r"\s*" + unit_pattern()))
    return _unit_cache[2]


def quantities(text: str) -> list[tuple[float, str, int, int, str]]:
    """Cantidades con unidad en un texto: [(valor, unidad, inicio, fin, texto)]."""
    folded = fold(text)
    out = []
    for m in _qty_rx().finditer(folded):
        # evita leer el número de un modelo ("H900", "Run20"): la cifra no puede venir pegada a una letra
        if m.start() > 0 and folded[m.start() - 1].isalpha():
            continue
        unit = canon_unit(m.group(2))
        if unit:
            out.append((to_number(m.group(1)), unit, m.start(), m.end(), m.group(0)))
    return out


# Palabras que pueden seguir a una cifra sin ser su unidad («12 aprox.», «2 de ancho»).
NOT_UNITS = {"aprox", "aproximadamente", "de", "a", "y", "o", "en", "con", "por", "hasta", "nominal", "max", "maximo",
             "minimo", "pico", "util", "total", "continua", "promedio", "x", "al", "del", "segun", "unidades", "piezas",
             "pzs", "niveles", "velocidades", "puestos", "puertos", "programas", "ciclos", "modos", "personas"}
UNIT_TOKEN_RX = re.compile(r"^([a-z°µ\"'³²]{1,8}(?:/[a-z]{1,4})?)\.?(?=$|[\s,;)(])")


def unknown_unit_token(rest: str) -> Optional[str]:
    """Palabra corta pegada a la cifra que parece una unidad pero no está entre las conocidas («lbs.», «qt»)."""
    m = UNIT_TOKEN_RX.match(rest)
    if not m or m.group(1) in NOT_UNITS or canon_unit(m.group(1)):
        return None
    return m.group(1)


VOLT_RX = re.compile(r"(\d{2,3})\s*(?:[-–/]|a)\s*(\d{2,3})\s*v(?![a-z])|(\d{2,3})\s*v(?![a-z])", re.IGNORECASE)


def parse_voltage(text: str) -> Optional[tuple[int, int, str]]:
    m = VOLT_RX.search(fold(text))
    if not m:
        return None
    if m.group(3):
        v = int(m.group(3))
        return v, v, f"{v} V"
    lo, hi = sorted((int(m.group(1)), int(m.group(2))))
    return lo, hi, f"{lo}-{hi} V"


@lru_cache(maxsize=1)
def _res_names() -> dict[str, str]:
    names = config.load()["extraction"]["resolution_names"]
    return {fold(alias): canon for canon, aliases in names.items() for alias in aliases}


def parse_resolution(text: str) -> Optional[str]:
    t = fold(text)
    m = re.search(r"(\d{3,4})\s*[x×]\s*(\d{3,4})", t)
    if m:
        return f"{m.group(1)}x{m.group(2)}"
    for alias in sorted(_res_names(), key=len, reverse=True):
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", t):
            return _res_names()[alias]
    return None


def resolution_display(canon: str) -> str:
    label = config.load()["extraction"].get("resolution_labels", {}).get(canon)
    return f"{canon} ({label})" if label else canon


@dataclass
class Parsed:
    value: Any                 # float | int | bool | str
    unit: Optional[str]        # unidad en la que vino (puede diferir de la del atributo → R07)
    key: str                   # clave de comparación
    display: str               # cómo se muestra
    complement: Optional[str] = None   # resto del texto ("+ 21 h estuche", "+ pulso")
    unknown_unit: bool = False         # la fuente escribe una unidad que no se reconoce («220 lbs»)


YES = {"si", "sí", "yes", "incluye", "true"}
NO = {"no", "false", "no incluye"}


def parse_value(spec: AttributeSpec, raw: str, unit_hint: str | None = None) -> Optional[Parsed]:
    """Interpreta `raw` según la plantilla. None si el texto no contiene un valor del tipo pedido."""
    text = (raw or "").strip()
    if not text:
        return None
    f = fold(text)

    if spec.type == "sí/no":
        word = f.split(" ")[0].rstrip(".,")
        if word in {fold(y) for y in YES}:
            return Parsed(True, None, "true", "Sí")
        if word in NO:
            return Parsed(False, None, "false", "No")
        return None

    if spec.name == "resolución":
        canon = parse_resolution(text)
        return Parsed(resolution_display(canon), None, canon, resolution_display(canon)) if canon else None

    if spec.unit == "V":
        v = parse_voltage(text)
        return Parsed(v[2], "V", fold(v[2]), v[2]) if v else None

    if spec.type == "entero":
        m = re.match(r"\D*?(\d+)\s*(.*)$", text)
        if not m:
            return None
        n = int(m.group(1))
        rest = m.group(2).strip()
        # "4 + pulso" → 4, complemento "+ pulso"; "2 HDMI" → 2 (el resto es solo la unidad)
        complement = rest if rest.startswith("+") else None
        return Parsed(n, None, str(n), str(n), complement=complement)

    if spec.type == "número":
        qs = quantities(text)
        if qs:
            value, unit, _, end, _ = qs[0]
        else:
            m = re.search(NUM, f)
            if not m:
                return None
            value, end = to_number(m.group(1)), m.end()
            # Una unidad escrita que no se reconoce no se reemplaza por la del atributo: «220 lbs» no son 220 kg.
            odd = (unit_hint.strip() if unit_hint and not canon_unit(unit_hint) else None) or \
                unknown_unit_token(f[end:].strip())
            if odd:
                shown = f"{fmt_number(value)} {odd}"
                return Parsed(value, odd, fold(shown), shown, unknown_unit=True)
            # sin unidad escrita: la da la etiqueta de la ficha (p. ej. "HDMI 3") o la pista del modelo
            unit = canon_unit(unit_hint) or spec.unit
        rest = f[end:].strip(" +,;")
        complement = None
        if re.search(r"\d", rest):
            m = re.search(r"\+.*$", text)
            complement = m.group(0).strip() if m else None
        return Parsed(value, unit, f"{fmt_number(value)} {unit}", f"{fmt_number(value)} {unit}", complement=complement)

    # texto libre: la clave ignora plurales ("negros" ≡ "Negro") y signos
    clean = re.sub(r"\s+", " ", text).strip(" .")
    return Parsed(clean, None, text_key(clean), clean)


ENERGY_RX = re.compile(r"(?<![A-Za-z])([A-G]\+{0,3})(?=[\s.,;)]|$)")


def find_energy_class(text: str) -> Optional[str]:
    """"eficiencia energética A+." → "A+"."""
    m = ENERGY_RX.search(text or "")
    return m.group(1) if m else None


def find_resolution_text(text: str) -> Optional[str]:
    """Fragmento literal que nombra la resolución ("3840 x 2160", "4K"), para citarlo tal cual."""
    m = re.search(r"\d{3,4}\s*[x×]\s*\d{3,4}", text or "")
    if m:
        return m.group(0)
    f = fold(text)
    for alias in sorted(_res_names(), key=len, reverse=True):
        mm = re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", f)
        if mm:
            return text[mm.start():mm.end()]
    return None


def find_voltage_text(text: str) -> Optional[str]:
    m = VOLT_RX.search(text or "")
    return m.group(0) if m else None


def numbers_in(text: str) -> list[str]:
    return [fmt_number(to_number(n)) for n in re.findall(NUM, fold(text))]


def quote(text: str) -> str:
    """Texto entre comillas angulares sin el punto final (evita «….».)."""
    return f"«{(text or '').strip().rstrip('.')}»"


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("es") and word[-3] not in "aeiou":
        return word[:-2]
    if len(word) > 3 and word.endswith("s"):
        return word[:-1]
    return word


def text_key(text: str) -> str:
    words = re.findall(r"[a-z0-9+]+", fold(text))
    return " ".join(_singular(w) for w in words)
