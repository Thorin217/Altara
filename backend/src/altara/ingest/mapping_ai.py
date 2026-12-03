"""Propuesta de mapeo de columnas con IA: encabezados + filas de muestra → campo del alta.

La IA solo propone; una persona confirma en la interfaz. Los nombres de columna se
limitan a los que existen (enum), así que la IA no puede inventar una columna.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field, create_model

from altara.ingest.excel_reader import FIELDS
from altara.llm import prompts
from altara.llm.client import LLMClient


def propose(headers: list[str], samples: list[list[str]], llm: LLMClient) -> tuple[dict[str, str], object]:
    options = tuple(dict.fromkeys(h for h in headers if h))
    if not options:
        return {}, None
    Col = Optional[Literal[options]]  # type: ignore[valid-type]
    Schema = create_model("MapeoColumnas", **{
        key: (Col, Field(None, description=f"Columna que contiene: {label}" + (" (obligatorio)" if req else "")))
        for key, label, req, _ in FIELDS
    })
    table = [" | ".join(headers)] + [" | ".join(r[:len(headers)]) for r in samples]
    prompt = "Encabezados y filas de muestra de la hoja de alta:\n" + "\n".join(table)
    res = llm.generate(step="extraction", product_id="mapeo", system=prompts.MAP_COLUMNS, prompt=prompt, schema=Schema)
    data = {k: v for k, v in res.data.model_dump().items() if v}
    used: set[str] = set()
    out = {}
    for key, *_ in FIELDS:                       # una columna por campo, en orden de prioridad
        col = data.get(key)
        if col and col not in used:
            out[key] = col
            used.add(col)
    return out, res
