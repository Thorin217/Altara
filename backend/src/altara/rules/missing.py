"""R05 · Obligatorios de la categoría sin candidato válido → FALTANTE_OBLIGATORIO."""
from __future__ import annotations


def missing_required(required: list[str], present: set[str]) -> list[str]:
    return [a for a in required if a not in present]
