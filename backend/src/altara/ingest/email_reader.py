"""Correos de aclaración del proveedor: texto plano (De / Fecha / Asunto, o From / Date /
Subject) o un .eml exportado del cliente de correo."""
from __future__ import annotations

import email
import re
from email import policy
from pathlib import Path

from altara.ingest.dates import parse_es_date
from altara.models import EmailMessage, ProductBase
from altara.normalize import fold

_HEADERS = {"de": "sender", "from": "sender", "remitente": "sender",
            "fecha": "date", "date": "date", "enviado": "date", "sent": "date",
            "asunto": "subject", "subject": "subject", "tema": "subject"}
EMAIL_SUFFIXES = (".txt", ".eml")


def _read_eml(path: Path) -> EmailMessage:
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    if body is not None and body.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith(">")]
    return EmailMessage(doc_id=path.name, sender=str(msg.get("from", "")), date=parse_es_date(str(msg.get("date", ""))),
                        subject=str(msg.get("subject", "")), body_lines=lines)


def read_email(path: Path) -> EmailMessage:
    if path.suffix.lower() == ".eml":
        return _read_eml(path)
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    lines = text.splitlines()
    meta = {"sender": "", "date": None, "subject": ""}
    body_start = 0
    for i, line in enumerate(lines):
        key, sep, value = line.partition(":")
        field = _HEADERS.get(key.strip().lower()) if sep else None
        if field:
            meta[field] = value.strip()
            body_start = i + 1
        elif line.strip() == "" and any(meta.values()):
            body_start = i + 1
            break
    body = [l.strip() for l in lines[body_start:] if l.strip()]
    return EmailMessage(
        doc_id=path.name,
        sender=meta["sender"],
        date=parse_es_date(meta["date"] or ""),
        subject=meta["subject"],
        body_lines=body,
    )


def mentions_product(email: EmailMessage, product: ProductBase) -> bool:
    """R06 exige que la aclaración identifique el producto: SKU o modelo en el texto."""
    haystack = fold(" ".join([email.subject, *email.body_lines]))
    return fold(product.sku) in haystack or (len(product.model) >= 3 and fold(product.model) in haystack)
