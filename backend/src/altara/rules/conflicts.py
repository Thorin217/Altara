"""R04 · R06 · R07 · Resolución de un atributo a partir de sus candidatos verificados.

  · interpreta cada candidato según la plantilla (normalize.parse_value);
  · convierte unidades de forma exacta, guardando el valor fuente (R07);
  · agrupa los candidatos que dicen lo mismo («4K» ≡ «3840 x 2160»);
  · si hay valores distintos y un correo posterior afirma uno, lo aplica como corrección (R06);
  · si no, deja el conflicto sin resolver con todos los valores y sus citas (R04).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from altara.models import AttributeValue, Conflict, Evidence, Fragment
from altara.normalize import Parsed, fmt_number, fold, parse_value, quote
from altara.rules.corrections import is_newer, is_superseded_mention
from altara.rules import units as unit_rules
from altara.templates import AttributeSpec, Candidate
from altara.ingest.dates import format_es_date


@dataclass
class Item:
    parsed: Parsed
    candidate: Candidate
    fragment: Fragment
    source_display: Optional[str] = None   # valor original si hubo conversión
    conversion: Optional[str] = None

    @property
    def evidence(self) -> Evidence:
        f = self.fragment
        return Evidence(source_type=f.source_type, doc_id=f.doc_id, location=f.location,
                        quote=self.candidate.quote, doc_date=f.doc_date)


@dataclass
class Resolution:
    value: Optional[AttributeValue] = None
    conflict: Optional[Conflict] = None
    notes: list[str] = field(default_factory=list)
    unparsed: int = 0
    corrected: bool = False
    sources: int = 0                       # documentos distintos que respaldan el valor final
    gaps: list["UnitGap"] = field(default_factory=list)   # valores que la fuente da en otra unidad


@dataclass
class UnitGap:
    """La fuente da el dato, pero en una unidad que no se puede convertir todavía."""
    attribute: str
    value: str                 # «220 lbs»
    unit: str                  # unidad tal como se reconoció («lb») o como viene escrita («lbs»)
    target: str                # unidad del atributo («kg»)
    known: bool                # la unidad es conocida (falta el factor) o no se reconoce
    doc: str
    quote: str


# (token tal como viene, unidad destino, cita) → unidad conocida o None. La IA solo elige entre unidades existentes.
UnitResolver = Callable[[str, str, str], Optional[str]]


def _cell(frag: Fragment) -> Optional[str]:
    """Valor de una fila de la ficha técnica («Autonomía 7 h + 21 h estuche» → «7 h + 21 h estuche»)."""
    if frag.source_type != "ficha_pdf" or not frag.label:
        return None
    return frag.text[len(frag.label):].strip() if frag.text.startswith(frag.label) else None


def _parse(spec: AttributeSpec, c: Candidate, frag: Fragment, liters_per_ft3: float,
           resolver: Optional[UnitResolver] = None) -> "Item | UnitGap | None":
    raw = c.value if not c.unit or c.unit in c.value else f"{c.value} {c.unit}"
    cell = _cell(frag)
    if cell:
        # La IA (o el extractor) solo decide qué fila corresponde al atributo; el valor lo lee el código
        # de la celda citada. Así «7 h + 21 h estuche» no se parte en dos valores.
        raw, c = cell, c.model_copy(update={"value": cell, "unit": None})
    p = parse_value(spec, raw, unit_hint=c.unit)
    if p is None:
        return None
    if spec.type != "número" or not spec.unit:
        return None if p.unknown_unit else Item(p, c, frag)
    interpreted = None
    if p.unknown_unit:
        unit = resolver(p.unit, spec.unit, c.quote) if resolver else None
        if not unit:
            return UnitGap(spec.name, p.display, p.unit, spec.unit, False, frag.doc_id, c.quote)
        interpreted = f"«{p.unit}» se interpretó como {unit} (IA)"
        shown = f"{fmt_number(p.value)} {unit}"
        p = Parsed(p.value, unit, fold(shown), shown, p.complement)
    if p.unit == spec.unit:
        return Item(p, c, frag, conversion=interpreted)
    done = unit_rules.convert(float(p.value), p.unit, spec.unit, liters_per_ft3)
    if done is None:
        return UnitGap(spec.name, p.display, p.unit, spec.unit, True, frag.doc_id, c.quote)
    value, formula = done
    shown = f"{fmt_number(value)} {spec.unit}"
    converted = Parsed(value, spec.unit, shown, shown, p.complement)
    return Item(converted, c, frag, source_display=p.display,
                conversion=f"{formula} · {interpreted}" if interpreted else formula)


def from_doc(f: Fragment) -> str:
    """«del alta del proveedor (Excel)» · «de Orbit_Fichas_02.pdf»."""
    return "del alta del proveedor (Excel)" if f.source_type.startswith("excel") else f"de {f.doc_id}"


def _attr(spec: AttributeSpec, items: list[Item], status: str, **extra) -> AttributeValue:
    first = items[0]
    complement = next((i.parsed.complement for i in items if i.parsed.complement), None)
    conv = next((i for i in items if i.conversion), None)
    value = first.parsed.value
    unit = spec.unit if spec.type == "número" else None
    return AttributeValue(
        name=spec.name, value=value, unit=unit,
        source_value=extra.pop("source_value", conv.source_display if conv else None),
        conversion=conv.conversion if conv else None,
        evidence=[i.evidence for i in items],
        status="convertido" if (conv and status == "ok") else status,
        complement=complement,
        **extra,
    )


def _date(f: Fragment) -> str:
    return format_es_date(f.doc_date) if f.doc_date else "sin fecha"


def resolve(spec: AttributeSpec, candidates: list[Candidate], fragments: dict[str, Fragment],
            liters_per_ft3: float, clarification_trusted: bool = True,
            unit_resolver: Optional[UnitResolver] = None) -> Resolution:
    res = Resolution()
    superseded: list[tuple[Candidate, Fragment]] = []
    items: list[Item] = []
    for c in candidates:
        frag = fragments[c.fragment_id]
        if is_superseded_mention(c.quote):
            superseded.append((c, frag))   # «el dato 1.5 L … no debe utilizarse»: no lo afirma
            continue
        item = _parse(spec, c, frag, liters_per_ft3, unit_resolver)
        if isinstance(item, UnitGap):
            res.gaps.append(item)
            continue
        if item is None:
            res.unparsed += 1
            continue
        items.append(item)
    if not items:
        return res

    groups: dict[str, list[Item]] = {}
    for it in items:
        groups.setdefault(it.parsed.key, []).append(it)

    if len(groups) == 1:
        only = next(iter(groups.values()))
        res.value = _attr(spec, only, "ok")
        res.sources = len({i.fragment.doc_id.split("!")[0] for i in only})
        return res

    # Varios valores: ¿un correo posterior del proveedor afirma uno de ellos? (R06)
    asserted = [(key, g) for key, g in groups.items() if any(i.fragment.source_type == "correo" for i in g)]
    if clarification_trusted and len(asserted) == 1:
        key, winner = asserted[0]
        mail = next(i for i in winner if i.fragment.source_type == "correo")
        others = [i for k, g in groups.items() if k != key for i in g]
        if is_newer(mail.fragment, [i.fragment for i in others]):
            old = others[0]
            note = (f"{mail.fragment.doc_id} ({_date(mail.fragment)}) indica {quote(mail.candidate.quote)}. "
                    f"Reemplaza {old.parsed.display} {from_doc(old.fragment)}.")
            if superseded:
                note += f" El proveedor aclara: {quote(superseded[0][0].quote)}."
            res.value = _attr(spec, winner, "corregido_por_aclaracion",
                              source_value=old.source_display or old.parsed.display, correction_note=note)
            res.corrected = True
            res.sources = len({i.fragment.doc_id.split("!")[0] for i in winner})
            res.conflict = Conflict(
                attribute=spec.name, resolved=True, resolution=note,
                candidates=[_attr(spec, g, "en_conflicto") for g in groups.values()],
            )
            return res

    res.conflict = Conflict(attribute=spec.name, resolved=False,
                            candidates=[_attr(spec, g, "en_conflicto") for g in groups.values()])
    return res
