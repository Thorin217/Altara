"""Paso 1 · Ingesta determinística (sin IA).

Convierte el paquete en fragmentos citables por producto. Nada aquí interpreta
valores: solo se separa y se ubica el texto, para que la cita de la IA se pueda
verificar después contra el fragmento exacto.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from altara import config
from altara.ingest import email_reader, excel_reader, pdf_reader
from altara.ingest.excel_reader import NeedsMapping, SheetLayout  # noqa: F401  (reexportados)
from altara.models import Category, Fragment, ProductBase, ProductSources, PublicationRule
from altara.normalize import fold


@dataclass
class Package:
    products: list[ProductSources]
    taxonomy: dict[str, Category]
    rules: list[PublicationRule]
    warnings: list[str]
    layout: excel_reader.SheetLayout | None = None
    excel_name: str = ""
    formats: dict[str, str] = field(default_factory=dict)     # documento → cómo se leyó

    def get(self, product_id: str) -> ProductSources:
        return next(p for p in self.products if p.base.product_id == product_id)


def _excel_fragments(p: ProductBase, layout: excel_reader.SheetLayout) -> list[tuple]:
    cell = lambda key: f"{layout.sheet}!{layout.letter(key)}{p.row}"   # noqa: E731
    return [
        ("excel_titulo", cell("supplier_title"), "Título del proveedor", p.supplier_title),
        ("excel_campo", cell("supplier_category"), "Categoría del proveedor", p.supplier_category),
        ("excel_texto_libre", cell("free_text"), "Texto libre del proveedor", p.free_text),
    ]


def _master_taxonomy() -> tuple[dict[str, Category], list[PublicationRule]]:
    """Taxonomía y reglas del paquete de referencia, cuando el Excel recibido no las trae."""
    xlsx = config.input_file("excel", config.path("input"))
    if not xlsx.exists():
        return {}, []
    return excel_reader.read_taxonomy(xlsx), excel_reader.read_rules(xlsx)


def load_package(input_dir: Path | None = None, *, layout: excel_reader.SheetLayout | None = None,
                 mappings: dict[str, dict] | None = None,
                 taxonomy: dict[str, Category] | None = None) -> Package:
    """Lee un paquete. layout/mappings: cómo leer un Excel con otras columnas (si falta y no se
    reconocen, se lanza excel_reader.NeedsMapping). taxonomy: la taxonomía maestra de Altara."""
    input_dir = Path(input_dir) if input_dir else config.path("input")
    xlsx = config.input_file("excel", input_dir)
    if not xlsx.exists():
        raise FileNotFoundError("El paquete no trae el Excel de alta.")
    pdf_dir = config.input_file("pdf_dir", input_dir)
    email_dir = config.input_file("email_dir", input_dir)
    warnings: list[str] = []

    layout = layout or excel_reader.detect_layout(xlsx, mappings)
    bases = excel_reader.read_products(xlsx, layout, warnings)
    if layout.source in ("automatico", "guardado", "manual"):
        how = {"automatico": "se reconocieron por sus nombres", "guardado": "se usó el formato guardado",
               "manual": "se asociaron a mano"}[layout.source]
        warnings.insert(0, f"{xlsx.name}: columnas distintas a las habituales ({how}).")
    if taxonomy is None:
        if excel_reader.has_sheet(xlsx, excel_reader.SHEET_TAXONOMY):
            taxonomy = excel_reader.read_taxonomy(xlsx)
        else:
            taxonomy = _master_taxonomy()[0]
    if not taxonomy:
        raise ValueError("No hay taxonomía para clasificar los productos.")
    rules = excel_reader.read_rules(xlsx) if excel_reader.has_sheet(xlsx, excel_reader.SHEET_RULES) \
        else _master_taxonomy()[1]
    sheets = pdf_reader.read_all(pdf_dir, bases, warnings)

    # correos: los que nombra el Excel y, si no, los que mencionan el SKU o el modelo
    mails = {}
    if email_dir.exists():
        for path in sorted(email_dir.rglob("*"), key=lambda x: x.name):
            if path.suffix.lower() in email_reader.EMAIL_SUFFIXES and path.is_file():
                try:
                    mails[path.name] = email_reader.read_email(path)
                except Exception as e:
                    warnings.append(f"{path.name}: no se pudo leer ({e}).")
    referenced = {b.clarification for b in bases if b.clarification}
    by_mention: dict[str, list] = {}
    for name, mail in mails.items():
        if name in referenced:
            continue
        hits = [b for b in bases if email_reader.mentions_product(mail, b)]
        if len(hits) == 1:
            by_mention.setdefault(hits[0].product_id, []).append(mail)
        elif len(hits) > 1:
            warnings.append(f"{name}: menciona varios productos ({', '.join(h.product_id for h in hits[:4])}); "
                            "no se asoció a ninguno.")
        else:
            warnings.append(f"{name}: no menciona el SKU ni el modelo de ningún producto.")

    products: list[ProductSources] = []
    for base in bases:
        frags: list[Fragment] = []

        def add(source_type, doc_id, location, text, label=None, doc_date=None):
            if not text:
                return
            frags.append(Fragment(
                fragment_id=f"F{len(frags) + 1:02d}", product_id=base.product_id,
                source_type=source_type, doc_id=doc_id, location=location, text=text,
                label=label, doc_date=doc_date,
            ))

        for st, doc_id, loc, text in _excel_fragments(base, layout):
            add(st, doc_id, loc, text)

        block = sheets.get(base.product_id)
        if block is None:
            warnings.append(f"{base.product_id}: sin ficha técnica")
        else:
            if block.sku and fold(block.sku) != fold(base.sku):
                warnings.append(f"{base.product_id}: SKU de la ficha ({block.sku}) ≠ Excel ({base.sku})")
            if base.datasheet and block.doc_id != base.datasheet:
                warnings.append(f"{base.product_id}: ficha esperada {base.datasheet}, encontrada en {block.doc_id}")
            n_line = 0
            for row in block.rows:
                if row.label:
                    add("ficha_pdf", block.doc_id, f"bloque {base.product_id} / fila {row.label}",
                        f"{row.label} {row.value}", label=row.label, doc_date=block.issue_date)
                else:
                    n_line += 1
                    add("ficha_pdf", block.doc_id, f"bloque {base.product_id} / línea {n_line}",
                        row.value, doc_date=block.issue_date)

        email_ok = None
        attached = []
        if base.clarification:
            mail = mails.get(base.clarification)
            if mail is None:
                warnings.append(f"{base.product_id}: no existe {base.clarification}")
            else:
                attached.append(mail)
                email_ok = email_reader.mentions_product(mail, base)
                if not email_ok:
                    warnings.append(f"{base.product_id}: {mail.doc_id} no menciona SKU ni modelo")
        for mail in by_mention.get(base.product_id, []):
            attached.append(mail)
            email_ok = True
        for mail in attached:
            add("correo", mail.doc_id, "asunto", mail.subject, doc_date=mail.date)
            for n, line in enumerate(mail.body_lines, start=1):
                add("correo", mail.doc_id, f"cuerpo línea {n}", line, doc_date=mail.date)

        products.append(ProductSources(base=base, fragments=frags, email_matches_product=email_ok))

    formats = {b.doc_id: b.layout for b in sheets.values()}
    return Package(products=products, taxonomy=taxonomy, rules=rules, warnings=warnings, layout=layout,
                   excel_name=xlsx.name, formats=formats)
