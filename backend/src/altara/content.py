"""Paso 5 · Contenido.

Título: plantilla en código (R02) = tipo + marca + modelo + diferenciador verificado,
dentro del largo máximo. Nunca reutiliza el título del proveedor.
Descripción: con IA, redactada SOLO a partir de los atributos validados (R09);
sin IA, o si la verificación falla, una descripción estándar desde los mismos atributos.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from altara import config
from altara.llm import prompts
from altara.llm.client import LLMClient, LLMResult
from altara.models import AttributeValue
from altara.normalize import fmt_number
from altara.templates import CategoryTemplate


def display(a: AttributeValue, with_complement: bool = True) -> str:
    if isinstance(a.value, bool):
        return "Sí" if a.value else "No"
    if isinstance(a.value, (int, float)) and a.unit:
        text = fmt_number(float(a.value))
        n = config.load()["templates"].get("min_decimals", {}).get(a.unit, 0)
        if n and "." not in text:
            text = f"{float(a.value):.{n}f}"
    else:
        text = str(a.value)
    if a.unit == "pulg":
        text = f'{text}"'
    elif a.unit:
        text = f"{text} {a.unit}"
    return f"{text} {a.complement}" if a.complement and with_complement else text


def title(brand: str, model: str, template: CategoryTemplate, attrs: dict[str, AttributeValue],
          max_chars: int) -> str:
    rules = config.load()["rules"]
    cid = template.category_id
    kind = rules["title_type"].get(cid, template.leaf)
    req = rules.get("title_type_requires", {}).get(cid)
    if req and req["attribute"] not in attrs:
        kind = req["otherwise"]
    suffix = rules.get("title_suffix", {})
    parts = [kind, brand, model]
    base = " ".join(parts)
    for name in rules["title_differentiator"].get(cid, []):
        a = attrs.get(name)
        if a is None:
            continue
        text = display(a, with_complement=False)
        if name in suffix:
            text = f"{text} {suffix[name]}"
        if text.lower() in base.lower():
            continue
        if len(f"{base} {text}") <= max_chars:
            base = f"{base} {text}"
    return base[:max_chars].rstrip()


def standard_description(title_text: str, template: CategoryTemplate, attrs: dict[str, AttributeValue]) -> str:
    specs = {a.name: a for a in template.attributes}
    items = [f"{specs[n].label}: {display(a)}" for n, a in attrs.items() if n in specs]
    if not items:
        return f"{title_text}."
    return f"{title_text}. " + "; ".join(items) + "."


class _Description(BaseModel):
    description: str = Field(description="Descripción de 2 a 4 frases, en español neutro")


def llm_description(product_id: str, title_text: str, template: CategoryTemplate,
                    attrs: dict[str, AttributeValue], notes: list[str], llm: LLMClient) -> tuple[str, LLMResult]:
    specs = {a.name: a for a in template.attributes}
    lines = [f"- {specs[n].label}: {display(a)}" for n, a in attrs.items() if n in specs]
    prompt = f"Producto: {title_text}\nCategoría: {template.path}\nAtributos validados:\n" + "\n".join(lines)
    res = llm.generate(step="content", product_id=product_id, system=prompts.DESCRIBE,
                       prompt=prompt, schema=_Description)
    return res.data.description.strip(), res
