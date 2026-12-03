"""Paso 6 · Verificador de contenido (R09).

Todo número de la descripción debe existir en el título o en los atributos validados
(incluidos sus datos complementarios). Si aparece uno que no está, la descripción se
reemplaza por la estándar y el producto lo registra.
"""
from __future__ import annotations

from altara.normalize import numbers_in


def unsupported_numbers(description: str, allowed_texts: list[str]) -> list[str]:
    allowed = {n for t in allowed_texts for n in numbers_in(t)}
    return sorted({n for n in numbers_in(description) if n not in allowed})
