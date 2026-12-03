"""Fechas en español del paquete ("05-sep-2025") → ISO."""
from __future__ import annotations

import re
from typing import Optional

_MONTHS = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12,
}
_RX = re.compile(r"(\d{1,2})-([a-záéíóú]{3})[a-záéíóú]*-(\d{4})", re.IGNORECASE)


_RX_LONG = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de|del)\s+(\d{4})", re.IGNORECASE)
_RX_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_RX_DMY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_RX_EN = re.compile(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})")          # "17 Sep 2025" (correos .eml)
_EN = {"jan": 1, "apr": 4, "aug": 8, "dec": 12}


def _iso(y, m, d) -> Optional[str]:
    try:
        y, m, d = int(y), int(m), int(d)
    except (TypeError, ValueError):
        return None
    if not (1 <= m <= 12 and 1 <= d <= 31 and 1900 < y < 2200):
        return None
    return f"{y:04d}-{m:02d}-{d:02d}"


def parse_es_date(text: str) -> Optional[str]:
    """«05-sep-2025», «5 de septiembre de 2025», «05/09/2025», «2025-09-05» o «Wed, 17 Sep 2025» → ISO."""
    text = text or ""
    if m := _RX.search(text):
        day, mon, year = m.groups()
        month = _MONTHS.get(mon.lower()[:3])
        return _iso(year, month, day) if month else None
    if m := _RX_LONG.search(text):
        day, mon, year = m.groups()
        month = _MONTHS.get(mon.lower()[:3])
        return _iso(year, month, day) if month else None
    if m := _RX_ISO.search(text):
        return _iso(*m.groups())
    if m := _RX_DMY.search(text):
        day, mon, year = m.groups()
        return _iso(year, mon, day)
    if m := _RX_EN.search(text):
        day, mon, year = m.groups()
        month = _MONTHS.get(mon.lower()[:3]) or _EN.get(mon.lower()[:3])
        return _iso(year, month, day) if month else None
    return None


_DOC_DATE = re.compile(r"(?:emisi[oó]n|fecha(?: de emisi[oó]n)?|actualizad[oa]|vigencia|versi[oó]n del)\s*[:\-]?\s*(.{6,30})",
                       re.IGNORECASE)


def find_doc_date(text: str) -> Optional[str]:
    """Fecha de emisión de un documento: la que sigue a «Emisión», «Fecha», «Actualizado»…"""
    for m in _DOC_DATE.finditer(text or ""):
        if d := parse_es_date(m.group(1)):
            return d
    return None


_NAMES = {v: k for k, v in _MONTHS.items() if k != "set"}


def format_es_date(iso: str) -> str:
    """"2025-09-17" → "17-sep-2025" (el formato de los documentos del proveedor)."""
    y, m, d = iso.split("-")
    return f"{d}-{_NAMES[int(m)]}-{y}"
