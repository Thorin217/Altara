"""Plantilla de extracción por categoría.

A partir de la taxonomía (leída del Excel) y de config.yaml se arma, para cada
categoría, la lista cerrada de atributos con su tipo y unidad, y el esquema de
respuesta que recibe el modelo. El modelo solo puede devolver esos campos, y por
cada uno una lista de candidatos con el fragmento citado y la cita textual.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Literal, Optional

from pydantic import BaseModel, Field, create_model

from altara import config
from altara.models import Category

AttrType = Literal["número", "entero", "sí/no", "texto"]


class AttributeSpec(BaseModel):
    name: str            # nombre canónico de la taxonomía, p. ej. "capacidad_l"
    key: str             # clave ASCII usada en el esquema del modelo, p. ej. "capacidad_l"
    label: str           # nombre visible, p. ej. "Capacidad"
    type: AttrType
    unit: Optional[str] = None
    required: bool


class CategoryTemplate(BaseModel):
    category_id: str
    path: str
    leaf: str
    attributes: list[AttributeSpec]


class Candidate(BaseModel):
    """Un valor encontrado en las fuentes. Puede haber varios por atributo."""

    value: str = Field(description="Valor tal como aparece en el fragmento, sin convertir unidades")
    unit: Optional[str] = Field(default=None, description="Unidad separada del valor, si la hay")
    fragment_id: str = Field(description="Id del fragmento citado, p. ej. F05")
    quote: str = Field(description="Copia textual del fragmento que respalda el valor")


def ascii_key(name: str) -> str:
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-zA-Z0-9_]", "_", text).lower()


def describe(name: str, required: bool) -> AttributeSpec:
    cfg = config.load().get("templates", {})
    labels = cfg.get("labels", {})
    explicit = cfg.get("attributes", {}).get(name)        # atributo administrado en la interfaz
    if explicit:
        return AttributeSpec(name=name, key=ascii_key(name), label=explicit["label"], type=explicit["type"],
                             unit=explicit.get("unit") or None, required=required)
    if name in cfg.get("boolean", []):
        typ, unit = "sí/no", None
    elif name in cfg.get("integer", []):
        typ, unit = "entero", None
    elif name in cfg.get("text", []):
        typ, unit = "texto", None
    else:
        unit = cfg.get("unit_overrides", {}).get(name)
        if unit is None:
            # el sufijo más largo gana (_kmh antes que _h)
            for suffix in sorted(cfg.get("units_by_suffix", {}), key=len, reverse=True):
                if name.endswith(suffix):
                    unit = cfg["units_by_suffix"][suffix]
                    break
        typ = "número" if unit and name not in cfg.get("unit_overrides", {}) else "texto"
    label = labels.get(name) or name.replace("_", " ").capitalize()
    return AttributeSpec(name=name, key=ascii_key(name), label=label, type=typ, unit=unit, required=required)


def template_for(category: Category) -> CategoryTemplate:
    attrs = [describe(a, True) for a in category.required] + [describe(a, False) for a in category.optional]
    return CategoryTemplate(category_id=category.category_id, path=category.path, leaf=category.leaf, attributes=attrs)


def extraction_model(template: CategoryTemplate) -> type[BaseModel]:
    """Modelo Pydantic dinámico: un campo por atributo, cada uno con una lista de candidatos."""
    fields = {}
    for a in template.attributes:
        hint = f"{a.label}" + (f" (se publica en {a.unit}; devuelve la unidad de la fuente)" if a.unit else "") + (" · obligatorio" if a.required else "")
        fields[a.key] = (list[Candidate], Field(default_factory=list, description=hint))
    return create_model(f"Extraccion_{template.category_id}", **fields)


def response_schema(template: CategoryTemplate) -> dict:
    return extraction_model(template).model_json_schema()
