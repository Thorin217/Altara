"""Lectura del Excel del paquete.

La hoja de alta no tiene que llamarse ni ordenarse como la del caso: se busca la hoja
y la fila de encabezados que más campos reconocen (con sinónimos). Si falta un campo
obligatorio, se pide a una persona que asocie las columnas (la IA puede proponer) y
el mapeo se guarda para el próximo Excel con los mismos encabezados.
La taxonomía y las reglas se leen aquí si el Excel las trae."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from altara.models import Category, ProductBase, PublicationRule
from altara.normalize import fold

SHEET_PRODUCTS = "Productos_Base"
SHEET_TAXONOMY = "Taxonomia"
SHEET_RULES = "Reglas_Publicacion"

# Campos del alta: clave, etiqueta, obligatorio, encabezados que se reconocen sin preguntar.
FIELDS: list[tuple[str, str, bool, list[str]]] = [
    ("product_id", "ID del producto", False, ["producto_id", "producto id", "id producto", "id", "codigo interno", "item id"]),
    ("supplier", "Proveedor", True, ["proveedor", "supplier", "vendor", "nombre proveedor", "razon social"]),
    ("sku", "SKU del proveedor", True, ["sku_proveedor", "sku proveedor", "sku", "codigo", "codigo proveedor",
                                        "referencia", "item", "item code", "part number"]),
    ("brand", "Marca", True, ["marca", "brand", "fabricante"]),
    ("model", "Modelo", True, ["modelo", "model", "nombre modelo"]),
    ("supplier_title", "Título del proveedor", True, ["titulo_proveedor", "titulo proveedor", "titulo", "nombre",
                                                       "nombre del producto", "nombre producto", "product name",
                                                       "title", "descripcion corta"]),
    ("supplier_category", "Categoría del proveedor", False, ["categoria_proveedor", "categoria proveedor",
                                                              "categoria", "category", "familia", "linea", "rubro"]),
    ("free_text", "Texto libre del proveedor", False, ["texto_libre_proveedor", "texto libre proveedor", "texto libre",
                                                       "descripcion", "descripcion larga", "detalle", "observaciones",
                                                       "description", "comentarios"]),
    ("list_price_usd", "Precio de lista (USD)", False, ["precio_lista_usd", "precio lista usd", "precio", "price",
                                                        "precio usd", "precio de lista"]),
    ("datasheet", "Ficha técnica (archivo)", False, ["ficha_tecnica", "ficha tecnica", "ficha", "datasheet",
                                                    "archivo ficha"]),
    ("clarification", "Aclaración (archivo)", False, ["aclaracion_proveedor", "aclaracion proveedor", "aclaracion",
                                                     "correo", "email", "archivo aclaracion"]),
]
FIELD_LABELS = {k: label for k, label, _, _ in FIELDS}
REQUIRED = [k for k, _, req, _ in FIELDS if req]
PRODUCT_SHEETS = {"productos_base", "productos base", "productos", "alta", "altas", "products", "items"}


def _norm(h) -> str:
    return re.sub(r"\s+", " ", fold(str(h or "")).replace("_", " ")).strip()


@dataclass
class SheetLayout:
    """Dónde está cada campo del alta en el Excel recibido."""
    sheet: str
    header_row: int                       # 1-based
    columns: dict[str, int]               # campo → índice de columna (0-based)
    headers: list[str]
    source: str = "estandar"              # estandar | plantilla | automatico | guardado | manual
    signature: str = ""

    def letter(self, field_: str) -> str:
        return get_column_letter(self.columns[field_] + 1) if field_ in self.columns else "?"


class NeedsMapping(Exception):
    """El Excel trae columnas que no se reconocen: hay que asociarlas antes de procesar."""

    def __init__(self, sheet: str, header_row: int, headers: list[str], proposal: dict[str, str | None],
                 samples: list[list[str]], signature: str, missing: list[str]):
        super().__init__(f"No se reconocen las columnas de {', '.join(FIELD_LABELS[m] for m in missing)}.")
        self.sheet, self.header_row, self.headers = sheet, header_row, headers
        self.proposal, self.samples, self.signature, self.missing = proposal, samples, signature, missing


def signature(headers: list[str]) -> str:
    return hashlib.sha1("|".join(sorted(_norm(h) for h in headers if _norm(h))).encode()).hexdigest()[:16]


def _auto_map(headers: list[str]) -> dict[str, int]:
    normed = [_norm(h) for h in headers]
    out: dict[str, int] = {}
    for key, _, _, synonyms in FIELDS:
        for syn in synonyms:
            syn = _norm(syn)
            idx = next((i for i, h in enumerate(normed) if h == syn and i not in out.values()), None)
            if idx is not None:
                out[key] = idx
                break
    return out


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _find_header(ws, max_rows: int = 10) -> tuple[int, list[str], dict[str, int]]:
    """La fila de encabezados es la que más campos reconoce entre las primeras filas."""
    best = (1, [], {})
    for idx, row in enumerate(ws.iter_rows(min_row=1, max_row=max_rows, values_only=True), start=1):
        headers = [_s(c) for c in row]
        mapped = _auto_map(headers)
        if len(mapped) > len(best[2]) or (not best[1] and any(headers)):
            best = (idx, headers, mapped)
    return best


def _samples(ws, header_row: int, n: int = 3) -> list[list[str]]:
    out = []
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if row and any(c is not None for c in row):
            out.append([_s(c)[:80] for c in row])
        if len(out) == n:
            break
    return out


def detect_layout(xlsx: Path, saved: dict[str, dict] | None = None) -> SheetLayout:
    """Ubica la hoja de alta y sus columnas. Orden: mapeo guardado → reconocimiento automático → pedir mapeo."""
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    candidates = []
    for ws in wb.worksheets:
        if _norm(ws.title) in {_norm(SHEET_TAXONOMY), _norm(SHEET_RULES)}:
            continue
        header_row, headers, mapped = _find_header(ws)
        score = len(mapped) + (5 if _norm(ws.title) in PRODUCT_SHEETS else 0)
        candidates.append((score, ws, header_row, headers, mapped))
    if not candidates:
        raise ValueError("El Excel no tiene hojas con productos.")
    _, ws, header_row, headers, mapped = max(candidates, key=lambda c: c[0])
    sig = signature(headers)
    if saved and sig in saved:
        cols = {k: headers.index(h) for k, h in saved[sig]["mapping"].items() if h in headers}
        if all(k in cols for k in REQUIRED):
            return SheetLayout(ws.title, header_row, cols, headers, "guardado", sig)
    missing = [k for k in REQUIRED if k not in mapped]
    if missing:
        raise NeedsMapping(ws.title, header_row, headers, {k: headers[i] for k, i in mapped.items()},
                           _samples(ws, header_row), sig, missing)
    standard = ws.title == SHEET_PRODUCTS and all(_norm(headers[i]) == _norm(FIELDS[[f[0] for f in FIELDS].index(k)][3][0])
                                                  for k, i in mapped.items())
    if not standard:   # la plantilla que Altara entrega a los proveedores también es un formato propio
        from altara.ingest.supplier_template import COLUMNS
        official = [c[0] for c in COLUMNS]
        if [h for h in headers if h][:len(official)] == official:
            return SheetLayout(ws.title, header_row, mapped, headers, "plantilla", sig)
    return SheetLayout(ws.title, header_row, mapped, headers, "estandar" if standard else "automatico", sig)


def layout_from_mapping(xlsx: Path, sheet: str, header_row: int, mapping: dict[str, str]) -> SheetLayout:
    """Mapeo confirmado por una persona (campo → encabezado)."""
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb[sheet]
    headers = [_s(c) for c in next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True))]
    cols = {}
    for k, h in mapping.items():
        if k not in FIELD_LABELS:
            raise ValueError(f"Campo desconocido: {k}")
        if h:
            if h not in headers:
                raise ValueError(f"La columna «{h}» no está en la hoja {sheet}.")
            cols[k] = headers.index(h)
    missing = [FIELD_LABELS[k] for k in REQUIRED if k not in cols]
    if missing:
        raise ValueError(f"Falta asociar: {', '.join(missing)}.")
    if len(set(cols.values())) != len(cols):
        raise ValueError("Una misma columna no puede asociarse a dos campos.")
    return SheetLayout(sheet, header_row, cols, headers, "manual", signature(headers))


def _rows(ws, header_row: int = 1):
    rows = ws.iter_rows(min_row=header_row, values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows)]
    for idx, row in enumerate(rows, start=header_row + 1):
        if row is None or all(c is None for c in row):
            continue
        yield idx, dict(zip(header, row))


def _split_attrs(v) -> list[str]:
    return [a.strip() for a in _s(v).split(";") if a.strip()]


def _price(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


def read_products(xlsx: Path, layout: SheetLayout | None = None,
                  warnings: list[str] | None = None) -> list[ProductBase]:
    layout = layout or detect_layout(xlsx)
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb[layout.sheet]
    out, seen = [], set()
    for row_idx, row in enumerate(ws.iter_rows(min_row=layout.header_row + 1, values_only=True),
                                  start=layout.header_row + 1):
        if row is None or all(c is None for c in row):
            continue
        get = lambda k: _s(row[layout.columns[k]]) if k in layout.columns and layout.columns[k] < len(row) else ""  # noqa: E731
        lacking = [FIELD_LABELS[k] for k in REQUIRED if not get(k)]
        if lacking:
            if warnings is not None:
                warnings.append(f"Fila {row_idx} de {layout.sheet}: sin {', '.join(lacking).lower()}; no se procesa.")
            continue
        pid = get("product_id") or f"F{row_idx:03d}"
        if pid in seen:
            if warnings is not None:
                warnings.append(f"Fila {row_idx}: el producto {pid} está repetido; se usa la primera fila.")
            continue
        seen.add(pid)
        price_col = layout.columns.get("list_price_usd")
        out.append(ProductBase(
            product_id=pid, row=row_idx, supplier=get("supplier"), sku=get("sku"), brand=get("brand"),
            model=get("model"), supplier_title=get("supplier_title"),
            supplier_category=get("supplier_category"), free_text=get("free_text"),
            list_price_usd=_price(row[price_col]) if price_col is not None and price_col < len(row) else None,
            datasheet=get("datasheet") or None, clarification=get("clarification") or None,
        ))
    return out


def has_sheet(xlsx: Path, name: str) -> bool:
    wb = load_workbook(xlsx, read_only=True)
    return any(_norm(ws.title) == _norm(name) for ws in wb.worksheets)


def read_taxonomy(xlsx: Path) -> dict[str, Category]:
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    out: dict[str, Category] = {}
    for _, r in _rows(wb[SHEET_TAXONOMY]):
        levels = [_s(r.get(k)) for k in ("Nivel_1", "Nivel_2", "Nivel_3") if _s(r.get(k))]
        cid = _s(r["Categoria_ID"])
        out[cid] = Category(
            category_id=cid,
            path=" > ".join(levels),
            leaf=levels[-1],
            required=_split_attrs(r.get("Atributos_Obligatorios")),
            optional=_split_attrs(r.get("Atributos_Opcionales")),
        )
    return out


def read_rules(xlsx: Path) -> list[PublicationRule]:
    wb = load_workbook(xlsx, read_only=True, data_only=True)
    return [
        PublicationRule(rule_id=_s(r["Regla_ID"]), topic=_s(r["Tema"]), text=_s(r["Regla"]))
        for _, r in _rows(wb[SHEET_RULES])
    ]
