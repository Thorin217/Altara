"""R01 · Clasificación sin IA y control de la clasificación de la IA.

Puntúa cada categoría con las palabras de config.yaml › classification, mirando la
fila «Tipo» de la ficha (peso 3), el título (2) y el texto libre (1). La categoría
del proveedor no puntúa: solo sirve para saber si hubo reclasificación.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from altara import config
from altara.models import Category, Fragment, ProductSources
from altara.normalize import fold

WEIGHT = {"tipo": 3, "excel_titulo": 2, "excel_texto_libre": 1}


@dataclass
class Classification:
    category_id: str
    evidence: Fragment | None
    certainty: str          # alta (palabra fuerte) · media (solo débil) · baja (sin señal o empate)
    note: str | None = None


def _has(text: str, word: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(fold(word))}(?![a-z0-9])", fold(text)) is not None


def _weight(f: Fragment) -> int:
    if f.source_type == "ficha_pdf":
        return WEIGHT["tipo"] if fold(f.label or "") == "tipo" else 0
    return WEIGHT.get(f.source_type, 0)


def classify(sources: ProductSources, taxonomy: dict[str, Category]) -> Classification:
    words = config.load()["classification"]
    scores: dict[str, float] = {}
    strong_hit: dict[str, Fragment] = {}
    best_frag: dict[str, tuple[float, Fragment]] = {}
    for f in sources.fragments:
        w = _weight(f)
        if not w:
            continue
        for cid in taxonomy:
            kw = words.get(cid, {})
            for strength, factor in (("strong", 1.0), ("weak", 0.4)):
                if any(_has(f.text, k) for k in kw.get(strength, [])):
                    score = w * factor
                    scores[cid] = scores.get(cid, 0) + score
                    if strength == "strong" and (cid not in strong_hit or _weight(strong_hit[cid]) < w):
                        strong_hit[cid] = f
                    if score > best_frag.get(cid, (0, None))[0]:
                        best_frag[cid] = (score, f)
                    break

    if not scores:
        first = next(iter(taxonomy))
        return Classification(first, None, "baja", "Ninguna fuente nombra el tipo de producto.")
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    cid, top = ranked[0]
    if len(ranked) > 1 and ranked[1][1] == top:
        return Classification(cid, best_frag[cid][1], "baja",
                              f"Las fuentes apuntan por igual a {taxonomy[cid].leaf} y {taxonomy[ranked[1][0]].leaf}.")
    if cid in strong_hit:
        return Classification(cid, strong_hit[cid], "alta")
    frag = best_frag[cid][1]
    return Classification(cid, frag, "media",
                          f"Categoría dudosa: las fuentes dicen «{frag.text.rstrip('.')}», que no confirma «{taxonomy[cid].leaf}».")


def supplier_matches(supplier_category: str, category: Category,
                     confirmed: dict[str, str] | None = None) -> bool:
    """¿La categoría del proveedor es equivalente a la elegida? (si no, es una reclasificación).
    confirmed: equivalencias confirmadas para ESTE proveedor ({categoría plegada: category_id})."""
    s = fold(supplier_category)
    if not s:
        return True
    if confirmed and s in confirmed:
        return confirmed[s] == category.category_id
    levels = [fold(x) for x in category.path.split(">")]
    aliases = [fold(x) for x in config.load()["classification"].get(category.category_id, {}).get("supplier", [])]
    return s in levels or s in aliases


def from_supplier_map(sources: ProductSources, taxonomy: dict[str, Category],
                      confirmed: dict[str, str] | None) -> Classification | None:
    """Si las fuentes no permiten clasificar, usa la equivalencia confirmada para el proveedor."""
    cid = (confirmed or {}).get(fold(sources.base.supplier_category))
    if cid not in taxonomy:
        return None
    frag = next((f for f in sources.fragments if f.source_type == "excel_campo"), None)
    return Classification(cid, frag, "media",
                          f"Categoría tomada de la equivalencia confirmada para {sources.base.supplier}: "
                          f"«{sources.base.supplier_category}» = {taxonomy[cid].leaf}.")


def evidence_text(f: Fragment | None) -> str:
    if f is None:
        return "Sin respaldo en las fuentes"
    doc = "Alta del proveedor (Excel)" if f.source_type.startswith("excel") else f.doc_id
    return f"{doc} · {f.location}: «{f.text.strip().rstrip('.')}»"
