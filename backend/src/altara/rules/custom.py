"""Reglas de contenido creadas por Arcadia desde la interfaz, sin programar.

Cada regla es de un tipo (un control genérico) con sus parámetros, un alcance
(categorías y proveedores; vacío = todos) y un efecto: «bloquea» envía el producto a
revisión, «informa» deja una nota. El mismo evaluador corre en el pipeline y en la
vista previa del constructor de reglas (contra el último procesamiento).

Tipos:
  rango        un atributo numérico debe estar entre un mínimo y un máximo
  obligatorio  atributos que deben estar presentes, además de los de la taxonomía
  prohibidas   palabras o frases que no pueden aparecer (título, descripción, textos del proveedor)
  permitidos   un atributo solo puede tomar ciertos valores
  ia           instrucción en lenguaje natural que evalúa la IA. Solo puede enviar a revisión,
               nunca aprobar, y debe citar el texto que incumple. Sin IA no se evalúa (queda nota).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from pydantic import BaseModel, Field

from altara.normalize import fold, numbers_in, text_key

KINDS = {
    "rango": "Rango de un valor",
    "obligatorio": "Dato obligatorio adicional",
    "prohibidas": "Palabras prohibidas",
    "permitidos": "Valores permitidos",
    "ia": "Regla en lenguaje natural (IA)",
}
FIELDS = {"titulo": "el título sugerido", "descripcion": "la descripción", "proveedor": "los textos del proveedor"}


class RuleConfigError(ValueError):
    pass


@dataclass
class CustomRule:
    rule_id: str
    topic: str
    kind: str
    config: dict
    effect: str = "bloquea"          # bloquea | informa
    text: str = ""

    @property
    def categories(self) -> list[str]:
        return self.config.get("categories") or []

    @property
    def suppliers(self) -> list[str]:
        return self.config.get("suppliers") or []

    def applies_to(self, category_id: str, supplier: str) -> bool:
        return (not self.categories or category_id in self.categories) and \
               (not self.suppliers or fold(supplier) in {fold(s) for s in self.suppliers})


@dataclass
class Attr:
    value: object
    unit: Optional[str]
    display: str


@dataclass
class Context:
    """Lo que una regla puede mirar de un producto ya procesado."""
    product_id: str
    category_id: str
    supplier: str
    title: str
    description: str
    supplier_text: str
    attrs: dict[str, Attr]
    labels: dict[str, str]                      # atributos de la plantilla de su categoría → etiqueta
    extra: dict = field(default_factory=dict)


@dataclass
class Finding:
    rule: CustomRule
    message: str
    blocking: bool


class IaVerdict(BaseModel):
    cumple: bool = Field(description="true si el producto cumple la regla")
    motivo: str = Field(description="Por qué no cumple, en una frase. Vacío si cumple.")
    cita: str = Field(description="Texto exacto del producto que incumple. Vacío si cumple.")


class IaFailure(IaVerdict):
    """La IA no respondió: la regla queda sin evaluar y el producto va a revisión (nunca se aprueba por omisión)."""


IaJudge = Callable[[CustomRule, Context], Optional[IaVerdict]]


def _number(a: Attr) -> float | None:
    if isinstance(a.value, bool):
        return None
    if isinstance(a.value, (int, float)):
        return float(a.value)
    nums = numbers_in(str(a.value))
    return float(nums[0]) if len(nums) == 1 else None


def _has_phrase(text: str, phrase: str) -> bool:
    p = fold(phrase).strip()
    return bool(p) and re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", fold(text)) is not None


def evaluate(rule: CustomRule, ctx: Context, judge: IaJudge | None = None) -> list[str]:
    """Mensajes de incumplimiento (vacío si cumple o si no aplica)."""
    if not rule.applies_to(ctx.category_id, ctx.supplier):
        return []
    c = rule.config
    label = lambda n: ctx.labels.get(n, n.replace("_", " "))   # noqa: E731

    if rule.kind == "rango":
        name = c.get("attribute")
        a = ctx.attrs.get(name)
        if a is None:
            return []          # si falta, lo controla R05 o una regla «obligatorio»
        v = _number(a)
        lo, hi = c.get("min"), c.get("max")
        if v is None:
            return [f"{label(name)}: «{a.display}» no es un número comparable con el rango exigido."]
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            unit = f" {a.unit}" if a.unit else ""
            limits = f"entre {lo:g} y {hi:g}{unit}" if lo is not None and hi is not None else \
                     f"de al menos {lo:g}{unit}" if lo is not None else f"de hasta {hi:g}{unit}"
            return [f"{label(name)}: {a.display}; la regla exige un valor {limits}."]
        return []

    if rule.kind == "obligatorio":
        return [f"{label(n)}: falta y la regla lo exige para esta categoría."
                for n in c.get("attributes", []) if n in ctx.labels and n not in ctx.attrs]

    if rule.kind == "prohibidas":
        texts = {"titulo": ctx.title, "descripcion": ctx.description, "proveedor": ctx.supplier_text}
        out = []
        for f in c.get("fields") or list(FIELDS):
            hits = [w for w in c.get("words", []) if _has_phrase(texts.get(f, ""), w)]
            if hits:
                out.append(f"{', '.join(f'«{w}»' for w in hits)} aparece en {FIELDS[f]}.")
        return out

    if rule.kind == "permitidos":
        name = c.get("attribute")
        a = ctx.attrs.get(name)
        allowed = c.get("values", [])
        if a is None or not allowed:
            return []
        if text_key(str(a.value)) not in {text_key(x) for x in allowed}:
            return [f"{label(name)}: «{a.display}» no está entre los valores permitidos ({', '.join(allowed)})."]
        return []

    if rule.kind == "ia":
        if judge is None:
            return []
        verdict = judge(rule, ctx)
        if verdict is None or verdict.cumple:
            return []
        if isinstance(verdict, IaFailure):
            return [verdict.motivo + "."]
        haystack = " ".join([ctx.title, ctx.description, ctx.supplier_text] + [a.display for a in ctx.attrs.values()])
        cited = verdict.cita.strip().strip("«»\"")
        if cited and fold(cited) in fold(haystack):
            return [f"{verdict.motivo.rstrip('.')}: «{cited}»."]
        return [f"{verdict.motivo.rstrip('.')} (la IA no citó un texto verificable; revisa el contenido)."]
    return []


def run(rules: list[CustomRule], ctx: Context, judge: IaJudge | None = None) -> tuple[list[Finding], list[str]]:
    """(hallazgos, notas). Las reglas de IA sin IA disponible dejan una nota."""
    findings, notes = [], []
    for rule in rules:
        if rule.kind == "ia" and judge is None:
            if rule.applies_to(ctx.category_id, ctx.supplier):
                notes.append(f"{rule.rule_id} ({rule.topic}) se evalúa solo al procesar con IA.")
            continue
        for msg in evaluate(rule, ctx, judge):
            findings.append(Finding(rule, msg, rule.effect == "bloquea"))
    return findings, notes


def validate(kind: str, config: dict, effect: str, attributes: dict[str, dict], categories: set[str]) -> dict:
    """Normaliza y valida la configuración de una regla. attributes: nombre → {type, unit, label}."""
    if kind not in KINDS:
        raise RuleConfigError("Tipo de regla no válido.")
    if effect not in ("bloquea", "informa"):
        raise RuleConfigError("Efecto no válido.")
    if kind == "ia" and effect != "bloquea":
        raise RuleConfigError("Una regla evaluada por IA solo puede enviar a revisión.")
    out: dict = {"categories": [c for c in config.get("categories") or [] if c],
                 "suppliers": [s.strip() for s in config.get("suppliers") or [] if s and s.strip()]}
    unknown = set(out["categories"]) - categories
    if unknown:
        raise RuleConfigError(f"Categorías que no existen: {', '.join(sorted(unknown))}.")

    def attr(key="attribute", numeric=False) -> str:
        name = config.get(key)
        if name not in attributes:
            raise RuleConfigError("Elige un atributo de la taxonomía.")
        if numeric and attributes[name]["type"] not in ("número", "entero"):
            raise RuleConfigError(f"{attributes[name]['label']} no es numérico: usa «Valores permitidos».")
        return name

    if kind == "rango":
        out["attribute"] = attr(numeric=True)
        for k in ("min", "max"):
            v = config.get(k)
            if v in (None, ""):
                out[k] = None
                continue
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                raise RuleConfigError("El mínimo y el máximo deben ser números.")
        if out["min"] is None and out["max"] is None:
            raise RuleConfigError("Indica al menos un mínimo o un máximo.")
        if out["min"] is not None and out["max"] is not None and out["min"] > out["max"]:
            raise RuleConfigError("El mínimo no puede ser mayor que el máximo.")
    elif kind == "obligatorio":
        names = [n for n in config.get("attributes") or [] if n]
        if not names or any(n not in attributes for n in names):
            raise RuleConfigError("Elige uno o más atributos de la taxonomía.")
        out["attributes"] = names
    elif kind == "prohibidas":
        words = [w.strip() for w in config.get("words") or [] if w and w.strip()]
        if not words:
            raise RuleConfigError("Escribe al menos una palabra o frase.")
        fields = [f for f in config.get("fields") or list(FIELDS) if f in FIELDS]
        if not fields:
            raise RuleConfigError("Elige dónde buscar las palabras.")
        out["words"], out["fields"] = words, fields
    elif kind == "permitidos":
        out["attribute"] = attr()
        values = [v.strip() for v in config.get("values") or [] if v and v.strip()]
        if not values:
            raise RuleConfigError("Escribe al menos un valor permitido.")
        out["values"] = values
    elif kind == "ia":
        instruction = (config.get("instruction") or "").strip()
        if len(instruction) < 10:
            raise RuleConfigError("Describe la regla en una frase completa.")
        out["instruction"] = instruction[:600]
    return out


def describe(kind: str, config: dict, labels: dict[str, str], categories: dict[str, str],
             units: dict[str, str | None] | None = None) -> str:
    """Cómo se aplica la regla, en una frase para la tarjeta."""
    lab = lambda n: labels.get(n, n)   # noqa: E731
    if kind == "rango":
        lo, hi = config.get("min"), config.get("max")
        u = f" {(units or {}).get(config['attribute'])}" if (units or {}).get(config["attribute"]) else ""
        rng = f"entre {lo:g} y {hi:g}{u}" if lo is not None and hi is not None else \
              f"de al menos {lo:g}{u}" if lo is not None else f"de hasta {hi:g}{u}"
        what = f"{lab(config['attribute'])} debe ser {rng}."
    elif kind == "obligatorio":
        what = f"Exige {', '.join(lab(n) for n in config['attributes'])}."
    elif kind == "prohibidas":
        what = f"Busca {', '.join(f'«{w}»' for w in config['words'])} en {', '.join(FIELDS[f] for f in config['fields'])}."
    elif kind == "permitidos":
        what = f"{lab(config['attribute'])} solo puede ser {', '.join(config['values'])}."
    else:
        what = "La IA lee el título, la descripción, los atributos y los textos del proveedor; si no cumple, cita el texto."
    scope = []
    if config.get("categories"):
        scope.append(", ".join(categories.get(c, c) for c in config["categories"]))
    if config.get("suppliers"):
        scope.append("proveedores: " + ", ".join(config["suppliers"]))
    return what + (f" Aplica a {' · '.join(scope)}." if scope else " Aplica a todo el catálogo.")
