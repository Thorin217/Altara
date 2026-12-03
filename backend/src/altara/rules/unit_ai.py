"""Ayuda de IA con unidades. La IA interpreta; el código calcula; una persona aprueba cada factor.

- identify: «lbs.» → lb. Solo puede elegir entre unidades existentes (enum), así que no inventa una.
- propose_factor: factor para una conversión que falta. Queda como propuesta; el código lo compara
  con la tabla de referencia y no se aplica hasta que un administrador lo aprueba.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, create_model

from altara.llm import prompts
from altara.llm.client import LLMClient, LLMResult
from altara.normalize import known_units


def identify(token: str, target: str, quote: str, llm: LLMClient, product_id: str) -> tuple[Optional[str], LLMResult]:
    options = tuple(known_units())
    Schema = create_model("UnidadReconocida", unidad=(Optional[Literal[options]], Field(  # type: ignore[valid-type]
        None, description="Unidad de la lista equivalente a la escrita, o vacío")))
    prompt = (f"Unidad escrita: «{token}». El atributo se publica en {target}.\n"
              f"Texto de la fuente: «{quote}»\nUnidades de la lista: {', '.join(options)}")
    res = llm.generate(step="extraction", product_id=product_id, system=prompts.UNIT_IDENTIFY, prompt=prompt, schema=Schema)
    return res.data.unidad, res


class FactorProposal(BaseModel):
    convertible: bool
    unidad_origen: str = Field(description="Símbolo corto de la unidad de origen, p. ej. lb, gal, qt")
    factor: float = Field(description="destino = origen × factor")
    explicacion: str


def propose_factor(gap: dict, llm: LLMClient) -> tuple[Optional[dict], LLMResult]:
    prompt = (f"Convertir de «{gap['unit']}» a «{gap['target']}».\n"
              f"Ejemplo en la fuente: «{gap.get('quote', gap.get('value', ''))}»")
    res = llm.generate(step="extraction", product_id=gap.get("product_id", "unidades"), system=prompts.UNIT_FACTOR,
                       prompt=prompt, schema=FactorProposal)
    p: FactorProposal = res.data
    if not p.convertible or not p.factor or p.factor <= 0:
        return None, res
    unit = gap["unit"] if gap.get("known") else (p.unidad_origen.strip()[:16] or gap["unit"])
    return {"unit": unit, "factor": p.factor, "rationale": p.explicacion}, res
