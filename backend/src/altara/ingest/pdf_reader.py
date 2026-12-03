"""Fichas técnicas en PDF → bloques por producto con filas Especificación | Valor.

Se intenta, en orden:
  1. Formato del caso: cada bloque empieza con «P0XX | <Marca> <Modelo> | SKU <SKU>»
     y le sigue una tabla de dos columnas (tablas de pdfplumber, emparejadas en orden).
  2. Formato libre: se ubica cada producto por su SKU o su modelo en el texto; las
     tablas y líneas que siguen (hasta el próximo producto) son su ficha. Las líneas
     «Etiqueta: valor» se vuelven filas; el resto queda como texto citable.
  3. Ficha de un solo producto: si el PDF no nombra ningún producto, se asocia por el
     nombre del archivo (columna de ficha del Excel, SKU o modelo en el nombre).
Nada se interpreta aquí: solo se separa y ubica el texto para poder citarlo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
from pydantic import BaseModel

from altara.ingest.dates import find_doc_date, parse_es_date
from altara.models import ProductBase
from altara.normalize import fold

HEADER_RX = re.compile(r"^(P\d{3})\s*\|\s*(.+?)\s*\|\s*SKU\s+(\S+)\s*$", re.MULTILINE)
ISSUE_RX = re.compile(r"Emisi[oó]n:\s*([0-9]{1,2}-[A-Za-z]{3}-[0-9]{4})")
KV_RX = re.compile(r"^\s*([^:\t]{2,48}?)\s*(?::|\t|\s{3,}|\.{3,})\s*(.+?)\s*$")


class SpecRow(BaseModel):
    label: str          # vacío = línea de texto sin etiqueta
    value: str


class DatasheetBlock(BaseModel):
    doc_id: str
    product_id: str
    title: str
    sku: str
    issue_date: str | None
    rows: list[SpecRow]
    layout: str = "estandar"      # estandar | libre | archivo
    pages: list[int] = []


class PdfParseError(RuntimeError):
    pass


def _clean(cell) -> str:
    return re.sub(r"\s+", " ", str(cell or "")).strip()


# ------------------------------------------------------------------ 1 · formato del caso
def read_datasheet(pdf_path: Path) -> list[DatasheetBlock]:
    blocks: list[DatasheetBlock] = []
    issue_date = None
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if issue_date is None:
                m = ISSUE_RX.search(text)
                issue_date = parse_es_date(m.group(1)) if m else None
            headers = HEADER_RX.findall(text)
            tables = [t for t in page.extract_tables() if t and len(t[0]) >= 2]
            if len(headers) != len(tables):
                raise PdfParseError(
                    f"{pdf_path.name} p.{page_no}: {len(headers)} encabezados y {len(tables)} tablas"
                )
            for (pid, title, sku), table in zip(headers, tables):
                rows = []
                for cells in table:
                    label, value = _clean(cells[0]), _clean(cells[1])
                    if not label or label.lower().startswith("especificaci"):
                        continue
                    rows.append(SpecRow(label=label, value=value))
                blocks.append(DatasheetBlock(doc_id=pdf_path.name, product_id=pid, title=title, sku=sku,
                                             issue_date=None, rows=rows, pages=[page_no]))
    if not blocks:
        raise PdfParseError(f"{pdf_path.name}: sin encabezados de producto")
    for b in blocks:
        b.issue_date = issue_date
    return blocks


# ------------------------------------------------------------------ 2 · formato libre
@dataclass
class _Item:
    page: int
    top: float
    kind: str                    # anchor | table | line
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)
    product: ProductBase | None = None


def _anchor(text: str, products: list[ProductBase]) -> ProductBase | None:
    """Producto nombrado en la línea: por SKU (más fiable) o por marca + modelo."""
    f = fold(text)
    for p in products:
        if p.sku and re.search(rf"(?<![a-z0-9]){re.escape(fold(p.sku))}(?![a-z0-9])", f):
            return p
    for p in products:
        if p.model and len(p.model) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(fold(p.model))}(?![a-z0-9])", f) \
                and (not p.brand or fold(p.brand) in f):
            return p
    return None


def _items(pdf_path: Path, products: list[ProductBase]) -> tuple[list[_Item], str]:
    items: list[_Item] = []
    full_text = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            tables = [t for t in page.find_tables() if t.extract()]
            boxes = [t.bbox for t in tables]
            for t in tables:
                rows = [[_clean(c) for c in r if _clean(c)] for r in t.extract()]
                items.append(_Item(page_no, t.bbox[1], "table", rows=[r for r in rows if r]))
            for line in page.extract_text_lines(return_chars=False):
                text = _clean(line["text"])
                full_text.append(text)
                inside = any(b[0] - 1 <= line["x0"] and line["x1"] <= b[2] + 1 and b[1] - 1 <= line["top"] <= b[3] + 1
                             for b in boxes)
                if not text or inside:
                    continue
                p = _anchor(text, products)
                items.append(_Item(page_no, line["top"], "anchor" if p else "line", text=text, product=p))
    items.sort(key=lambda i: (i.page, i.top))
    return items, "\n".join(full_text)


def _rows_from_table(rows: list[list[str]]) -> list[SpecRow]:
    out = []
    for r in rows:
        if len(r) >= 2:
            label, value = r[0], " ".join(r[1:])
            if fold(label).startswith(("especificacion", "caracteristica", "atributo")) and \
                    fold(value).startswith(("valor", "detalle")):
                continue        # encabezado de la tabla
            out.append(SpecRow(label=label, value=value))
        elif r:
            out.append(SpecRow(label="", value=r[0]))
    return out


def _row_from_line(text: str) -> SpecRow:
    m = KV_RX.match(text)
    if m and not re.fullmatch(r"[\d\s.,]+", m.group(1)):
        return SpecRow(label=m.group(1).strip(), value=m.group(2).strip())
    return SpecRow(label="", value=text)


def read_free(pdf_path: Path, products: list[ProductBase]) -> tuple[list[DatasheetBlock], str]:
    """Bloques por producto nombrado en el PDF. Devuelve también el texto completo (para fechas)."""
    items, full_text = _items(pdf_path, products)
    date = find_doc_date(full_text)
    blocks: dict[str, DatasheetBlock] = {}
    current: DatasheetBlock | None = None
    for it in items:
        if it.kind == "anchor":
            p = it.product
            current = blocks.get(p.product_id) or DatasheetBlock(
                doc_id=pdf_path.name, product_id=p.product_id, title=f"{p.brand} {p.model}".strip(), sku=p.sku,
                issue_date=date, rows=[], layout="libre", pages=[])
            blocks[p.product_id] = current
            if it.page not in current.pages:
                current.pages.append(it.page)
            continue
        if current is None:
            continue           # portada o texto antes del primer producto
        new = _rows_from_table(it.rows) if it.kind == "table" else [_row_from_line(it.text)]
        current.rows.extend(r for r in new if r.value)
        if it.page not in current.pages:
            current.pages.append(it.page)
    return list(blocks.values()), full_text


def read_single(pdf_path: Path, product: ProductBase) -> DatasheetBlock:
    """El PDF entero es la ficha de un producto (asociado por el nombre del archivo)."""
    items, full_text = _items(pdf_path, [])
    rows: list[SpecRow] = []
    for it in items:
        rows.extend(_rows_from_table(it.rows) if it.kind == "table" else [_row_from_line(it.text)])
    return DatasheetBlock(doc_id=pdf_path.name, product_id=product.product_id,
                          title=f"{product.brand} {product.model}".strip(), sku=product.sku,
                          issue_date=find_doc_date(full_text), rows=[r for r in rows if r.value], layout="archivo",
                          pages=sorted({i.page for i in items}))


def _by_filename(pdf_path: Path, products: list[ProductBase]) -> tuple[ProductBase | None, str]:
    """(producto, cómo): «excel» si el Excel nombra este archivo en su columna de ficha; «nombre» si se dedujo."""
    name = fold(pdf_path.stem)
    for p in products:
        if p.datasheet and fold(Path(p.datasheet).stem) == name:
            return p, "excel"
    for p in products:
        if p.sku and fold(p.sku) in name:
            return p, "nombre"
    for p in products:
        if p.model and len(p.model) >= 3 and fold(p.model).replace(" ", "") in name.replace(" ", "").replace("_", ""):
            return p, "nombre"
    return None, ""


# ------------------------------------------------------------------ todas las fichas
def read_all(pdf_dir: Path, products: list[ProductBase] | None = None,
             warnings: list[str] | None = None) -> dict[str, DatasheetBlock]:
    """{product_id: bloque} de todas las fichas del directorio, con el lector que corresponda a cada PDF."""
    products = products or []
    by_id = {p.product_id: p for p in products}
    by_sku = {fold(p.sku): p for p in products if p.sku}
    warn = warnings if warnings is not None else []
    out: dict[str, DatasheetBlock] = {}

    def keep(block: DatasheetBlock):
        if block.product_id in out:
            if out[block.product_id].doc_id == block.doc_id:
                out[block.product_id].rows.extend(block.rows)
                return
            if products:
                warn.append(f"{block.product_id}: tiene ficha en {out[block.product_id].doc_id} y en {block.doc_id}; "
                            "se usa la primera.")
                return
            raise PdfParseError(f"{block.product_id} aparece en más de una ficha")
        out[block.product_id] = block

    for pdf in sorted(pdf_dir.rglob("*.pdf"), key=lambda x: x.name) if pdf_dir.exists() else []:
        try:
            blocks = read_datasheet(pdf)
        except PdfParseError:
            blocks = None
        except Exception as e:  # PDF dañado o cifrado
            warn.append(f"{pdf.name}: no se pudo abrir ({e}).")
            continue
        if blocks is not None:
            for b in blocks:
                if products and b.product_id not in by_id:
                    p = by_sku.get(fold(b.sku))      # el Excel usa otros ID: se asocia por SKU
                    if p is None:
                        warn.append(f"{pdf.name}: el bloque {b.product_id} (SKU {b.sku}) no está en el Excel.")
                        continue
                    b.product_id = p.product_id
                keep(b)
            continue
        if not products:
            raise PdfParseError(f"{pdf.name}: formato no reconocido")
        free, text = read_free(pdf, products)
        if free:
            warn.append(f"{pdf.name}: formato distinto al habitual; se ubicaron {len(free)} producto(s) por SKU o modelo.")
            for b in free:
                keep(b)
            continue
        if not text.strip():
            warn.append(f"{pdf.name}: no tiene texto (¿es un escaneo?); no se pudo leer.")
            continue
        single, how = _by_filename(pdf, products)
        if single:
            if how == "nombre":   # si el Excel lo nombra en su columna de ficha, es lo esperado: sin aviso
                warn.append(f"{pdf.name}: no nombra productos; se asoció a {single.product_id} por el nombre del archivo.")
            keep(read_single(pdf, single))
        else:
            warn.append(f"{pdf.name}: no se pudo asociar a ningún producto del Excel.")
    return out
