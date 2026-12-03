"""R06 · Correcciones del proveedor: cómo se reconoce un dato superado y quién es más reciente.

El Excel no trae fecha: se trata como el alta inicial, anterior a fichas y correos
(Correo_P009 lo llama «archivo de alta inicial»). Un correo posterior que nombra
el producto y afirma un valor reemplaza los valores anteriores distintos.
"""
from __future__ import annotations

from altara import config
from altara.models import Fragment
from altara.normalize import fold


def _markers(key: str) -> list[str]:
    return [fold(m) for m in config.load()["extraction"][key]]


def is_superseded_mention(text: str) -> bool:
    """«El dato 1.5 L … no debe utilizarse», «corresponde al lote anterior»: describe un dato viejo."""
    t = fold(text)
    return any(m in t for m in _markers("superseded_markers"))


def is_negation(text: str) -> bool:
    """«Sistema smart no indicado», «sin dato de voltaje»: afirma que el dato no existe."""
    t = fold(text)
    return any(m in t for m in _markers("negation_markers"))


def date_of(f: Fragment) -> str:
    """Fecha comparable. Sin fecha (Excel) = alta inicial, la más antigua."""
    return f.doc_date or "0000-00-00"


def is_newer(clarification: Fragment, others: list[Fragment]) -> bool:
    return all(date_of(clarification) > date_of(o) for o in others)
