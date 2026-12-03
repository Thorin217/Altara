"""Paso 2 · Clasificación y extracción de candidatos.

Dos implementaciones con la misma salida, {atributo: [Candidate]}:
  · sin IA: etiquetas de la ficha (config › label_aliases) y patrones sobre el texto libre;
  · con IA: Gemini con la plantilla de la categoría como esquema de respuesta.
Ninguna decide nada: devuelven TODO lo que encuentran, aunque se contradiga.
Elegir, corregir o escalar lo hace el motor de reglas (paso 4).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Optional

from pydantic import BaseModel, Field, create_model

from altara import config
from altara.llm import prompts
from altara.llm.client import LLMClient, LLMResult
from altara.models import Category, Fragment, ProductSources
from altara.rules import units as unit_rules
from altara.normalize import (
    canon_unit, find_energy_class, find_resolution_text, find_voltage_text, fmt_number, fold, quantities,
)
from altara.rules import classify as rules_classify
from altara.rules.corrections import is_negation, is_superseded_mention
from altara.templates import AttributeSpec, Candidate, CategoryTemplate, extraction_model

Candidates = dict[str, list[Candidate]]

TEXT_SOURCES = ("excel_titulo", "excel_texto_libre", "correo")


@dataclass
class Extraction:
    candidates: Candidates
    usage: list[LLMResult] = field(default_factory=list)


# ======================================================================== sin IA
def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def _clauses(sentence: str) -> list[tuple[int, int]]:
    """Cortes de una frase en cláusulas (", " · " y " · " x " · ";"), como rangos sobre el texto plegado."""
    f = fold(sentence)
    cuts = [0] + [m.end() for m in re.finditer(r",\s|;\s|\sy\s|\sx\s", f)] + [len(f) + 1]
    return list(zip(cuts, cuts[1:]))


def _keywords() -> dict[str, list[str]]:
    return {k: [fold(w) for w in v] for k, v in config.load()["extraction"]["text_keywords"].items()}


def _label_aliases(template: CategoryTemplate) -> dict[str, list[str]]:
    aliases = config.load()["extraction"]["label_aliases"]
    return {a.name: [fold(x) for x in aliases.get(a.name, [])] for a in template.attributes}


def _compatible(spec: AttributeSpec, unit: str) -> bool:
    return spec.type == "número" and spec.unit is not None and unit_rules.can_convert(unit, spec.unit)


def _other_spec_row(value: float, unit: str, target: str, pdf_rows: list[Fragment],
                    aliases: dict[str, list[str]]) -> Optional[Fragment]:
    """Fila de la ficha con el mismo valor y unidad que pertenece a otra especificación.
    «3.0 HP» en el título de P023 es la fila «Potencia pico», no la potencia continua."""
    for row in pdf_rows:
        if fold(row.label or "") in aliases.get(target, []):
            continue
        for v, u, *_ in quantities(row.text):
            if u == unit and abs(v - value) < 1e-9:
                return row
    return None


def extract_rules(sources: ProductSources, template: CategoryTemplate) -> Extraction:
    out: Candidates = {a.name: [] for a in template.attributes}
    specs = {a.name: a for a in template.attributes}
    aliases = _label_aliases(template)
    keywords = _keywords()
    pdf_rows = [f for f in sources.fragments if f.source_type == "ficha_pdf"]

    # 1 · Ficha técnica: cada fila cuya etiqueta corresponde a un atributo de la plantilla.
    for f in pdf_rows:
        label = fold(f.label or "")
        for name, names in aliases.items():
            if label in names:
                value = f.text[len(f.label or ""):].strip()
                out[name].append(Candidate(value=value, unit=None, fragment_id=f.fragment_id, quote=f.text))

    # 2 · Título, texto libre y correos, frase por frase.
    for f in sources.fragments:
        if f.source_type not in TEXT_SOURCES:
            continue
        for sentence in _sentences(f.text):
            if is_negation(sentence) or is_superseded_mention(sentence):
                continue   # niega el dato o describe uno superado: no es una afirmación
            fs = fold(sentence)
            clauses = _clauses(sentence)

            def add(name: str, value: str, unit: str | None = None):
                if name in out and not any(c.fragment_id == f.fragment_id and c.value == value for c in out[name]):
                    out[name].append(Candidate(value=value, unit=unit, fragment_id=f.fragment_id, quote=sentence))

            # cantidades con unidad → atributo numérico de esa unidad
            for value, unit, start, _, _ in quantities(sentence):
                if unit == "V":
                    continue
                # misma unidad primero; si ninguno, los que se pueden convertir («12 lb» → peso en kg)
                targets = [n for n, s in specs.items() if s.type == "número" and s.unit == unit] or \
                    [n for n, s in specs.items() if _compatible(s, unit)]
                if len(targets) > 1:   # varias con la misma unidad: decide la palabra clave de la cláusula
                    clause = next(fs[a:b] for a, b in clauses if a <= start < b)
                    targets = [n for n in targets if any(k in clause for k in keywords.get(n, []))]
                if len(targets) != 1:
                    continue
                if _other_spec_row(value, unit, targets[0], pdf_rows, aliases):
                    continue
                add(targets[0], fmt_number(value), unit)

            # enteros nombrados ("5 velocidades")
            for name, spec in specs.items():
                if spec.type != "entero":
                    continue
                for k in keywords.get(name, []):
                    m = re.search(rf"(\d+)\s+{re.escape(k)}", fs)
                    if m:
                        add(name, m.group(1))

            if "voltaje" in specs and (v := find_voltage_text(sentence)):
                add("voltaje", v)
            if "resolución" in specs and (r := find_resolution_text(sentence)):
                add("resolución", r)
            if "eficiencia_energética" in specs and any(k in fs for k in keywords.get("eficiencia_energética", [])):
                if e := find_energy_class(sentence):
                    add("eficiencia_energética", e)
    return Extraction(out)


# ======================================================================== con IA
def _documents(sources: ProductSources) -> str:
    b = sources.base
    lines = [f"Producto {b.product_id} · SKU {b.sku} · {b.brand} {b.model} · proveedor {b.supplier}", "<documento>"]
    for f in sources.fragments:
        date = f" · {f.doc_date}" if f.doc_date else ""
        lines.append(f"[{f.fragment_id}] ({f.doc_id} · {f.location}{date}) {f.text}")
    lines.append("</documento>")
    return "\n".join(lines)


def classify_llm(sources: ProductSources, taxonomy: dict[str, Category], llm: LLMClient):
    ids = tuple(taxonomy)
    Schema = create_model(
        "Clasificacion",
        category_id=(Literal[ids], Field(description="Categoría elegida de la taxonomía")),
        fragment_id=(str, Field(description="Fragmento que respalda la categoría, p. ej. F04")),
        quote=(str, Field(description="Cita textual del fragmento")),
        certain=(bool, Field(description="false si las fuentes no permiten decidir con seguridad")),
    )
    options = "\n".join(f"- {c.category_id}: {c.path}" for c in taxonomy.values())
    prompt = f"Taxonomía:\n{options}\n\n{_documents(sources)}"
    res = llm.generate(step="extraction", product_id=sources.base.product_id, system=prompts.CLASSIFY,
                       prompt=prompt, schema=Schema)
    d = res.data
    frag = next((f for f in sources.fragments if f.fragment_id == d.fragment_id), None)
    # Control en código: la cita debe estar en el fragmento citado (R03).
    from altara.verify_evidence import quote_in_fragment

    if frag is None or not quote_in_fragment(d.quote, frag.text):
        cls = rules_classify.Classification(d.category_id, None, "baja",
                                            "La IA no citó un fragmento válido para la categoría.")
    else:
        cls = rules_classify.Classification(d.category_id, frag, "alta" if d.certain else "media",
                                            None if d.certain else f"Categoría dudosa según la IA: «{d.quote}».")
    return cls, res


def extract_llm(sources: ProductSources, template: CategoryTemplate, llm: LLMClient) -> Extraction:
    Schema = extraction_model(template)
    attrs = "\n".join(
        f"- {a.key}: {a.label}" + (f" (se publica en {a.unit}; acepta cualquier unidad de la fuente)" if a.unit else "")
        + f" · {a.type}"
        + (" · obligatorio" if a.required else "")
        for a in template.attributes
    )
    prompt = f"Categoría: {template.path}\nAtributos a extraer:\n{attrs}\n\n{_documents(sources)}"
    res = llm.generate(step="extraction", product_id=sources.base.product_id, system=prompts.EXTRACT,
                       prompt=prompt, schema=Schema)
    by_key = {a.key: a.name for a in template.attributes}
    out: Candidates = {a.name: [] for a in template.attributes}
    for key, cands in res.data.model_dump().items():
        if key in by_key:
            out[by_key[key]] = [Candidate(**c) for c in cands]
    return Extraction(out, usage=[res])
