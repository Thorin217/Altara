"""Paso 3 · Verificador de evidencia (código, R03).

Normaliza (minúsculas, espacios, tildes, coma decimal) y exige que:
  1. el fragmento citado exista en el producto,
  2. la cita esté contenida en ese fragmento,
  3. cada número del valor aparezca en la cita.
Lo que falla se descarta y se cuenta como evidencia inválida, con su motivo.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from altara.models import Fragment
from altara.normalize import numbers_in
from altara.templates import Candidate


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"(?<=\d),(?=\d)", ".", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def quote_in_fragment(quote: str, fragment_text: str) -> bool:
    q = normalize(quote)
    return bool(q) and q in normalize(fragment_text)


@dataclass
class Rejected:
    attribute: str
    candidate: Candidate
    reason: str


def verify(candidates: dict[str, list[Candidate]], fragments: list[Fragment]
           ) -> tuple[dict[str, list[Candidate]], list[Rejected]]:
    by_id = {f.fragment_id: f for f in fragments}
    valid: dict[str, list[Candidate]] = {}
    rejected: list[Rejected] = []
    for attr, cands in candidates.items():
        valid[attr] = []
        for c in cands:
            frag = by_id.get(c.fragment_id)
            if frag is None:
                rejected.append(Rejected(attr, c, f"cita el fragmento {c.fragment_id}, que no existe"))
            elif not quote_in_fragment(c.quote, frag.text):
                rejected.append(Rejected(attr, c, f"la cita no aparece en {frag.doc_id} · {frag.location}"))
            elif any(n not in numbers_in(c.quote) for n in numbers_in(c.value)):
                rejected.append(Rejected(attr, c, f"el valor {c.value} no está en la cita"))
            else:
                valid[attr].append(c)
    return valid, rejected
