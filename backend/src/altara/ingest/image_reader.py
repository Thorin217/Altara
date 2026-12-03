"""Punto de extensión: fotos de producto y PDFs escaneados (fuera del alcance del paquete).

Plan: leer la imagen con un LLM multimodal (Gemini) o Document AI y devolver
fragmentos con ``source_type="imagen"``. Regla de negocio: una foto solo puede
respaldar atributos visuales (color), nunca especificaciones técnicas.
"""
from __future__ import annotations

from pathlib import Path

from altara.models import Fragment

VISUAL_ATTRIBUTES = {"color"}


def read_image(path: Path, product_id: str) -> list[Fragment]:  # pragma: no cover
    raise NotImplementedError("La ingesta de imágenes es un próximo paso; el paquete actual no trae imágenes.")
