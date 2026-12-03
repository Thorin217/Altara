"""Paquetes con otra estructura: columnas con otros nombres, fichas sin el formato del caso,
correos .eml sin columna de aclaración, y Excel con columnas que hay que asociar a mano."""
from pathlib import Path

import pytest
from openpyxl import Workbook

from altara.ingest import NeedsMapping, excel_reader, load_package
from altara.pipeline import process_package


def make_pdf(path: Path, lines: list[str]) -> None:
    """PDF mínimo de una página con líneas de texto (Helvetica, WinAnsi)."""
    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    ops = ["BT", "/F1 11 Tf", "14 TL", "50 780 Td"] + [f"({esc(l)}) Tj T*" for l in lines] + ["ET"]
    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))


def make_xlsx(path: Path, headers: list[str], rows: list[list], title: str | None = None, sheet="Hoja1") -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    if title:
        ws.append([title])
    ws.append(headers)
    for r in rows:
        ws.append(r)
    wb.save(path)


@pytest.fixture()
def other_format(tmp_path):
    """Un proveedor que envía todo distinto al caso."""
    (tmp_path / "fichas").mkdir()
    (tmp_path / "correos").mkdir()
    make_xlsx(tmp_path / "alta_orbit_octubre.xlsx",
              ["Proveedor", "Código", "Brand", "Modelo", "Nombre del producto", "Familia", "Descripción", "Precio"],
              [["Orbit Tech", "OR-BL700", "Orbit", "MixPro700", "Licuadora MixPro 700 1.5 L", "Cocina",
                "La hoja de alta inicial muestra capacidad de 1.5 L.", "$89.00"],
               ["Orbit Tech", "OR-BL950", "Orbit", "MixPro950", "Licuadora MixPro 950", "Cocina", "", 120],
               ["Orbit Tech", "", "Orbit", "SinCodigo", "Fila incompleta", "", "", None]],
              title="Alta de productos · Orbit Tech · octubre")
    # Ficha con otro formato: el producto se nombra por SKU y las especificaciones van como «Etiqueta: valor».
    make_pdf(tmp_path / "fichas" / "catalogo_orbit.pdf", [
        "Orbit Tech - Fichas de producto", "Actualizado: 05/09/2025", "",
        "Licuadora Orbit MixPro700 (SKU OR-BL700)",
        "Tipo: Licuadora", "Potencia: 700 W", "Capacidad: 1.5 L", "Velocidades: 4 + pulso", "Voltaje: 120 V",
        "Vaso: Vidrio templado", "Incluye recetario.",
    ])
    # Ficha de un solo producto, sin nombrarlo: se asocia por el nombre del archivo.
    make_pdf(tmp_path / "fichas" / "OR-BL950.pdf", [
        "Hoja tecnica", "Tipo: Licuadora", "Potencia: 950 W", "Capacidad: 2 L", "Velocidades: 6", "Voltaje: 110-120 V",
    ])
    (tmp_path / "correos" / "re_capacidad.eml").write_text(
        "From: catalogo@orbittech.example\nTo: altas@arcadia.example\nDate: Wed, 17 Sep 2025 10:00:00 -0600\n"
        "Subject: Capacidad correcta MixPro700\nContent-Type: text/plain; charset=utf-8\n\n"
        "La capacidad comercial y útil del vaso del modelo OR-BL700 es 1.7 L.\n"
        "El dato 1.5 L del archivo de alta inicial no debe utilizarse.\n", encoding="utf-8")
    return tmp_path


def test_other_excel_pdf_and_email_formats(other_format):
    pkg = load_package(other_format)
    assert pkg.layout.source == "automatico" and pkg.layout.header_row == 2
    assert [p.base.product_id for p in pkg.products] == ["F003", "F004"]      # sin columna de ID
    assert pkg.products[0].base.list_price_usd == 89.0
    assert any("Fila 5" in w for w in pkg.warnings)                         # fila sin SKU
    assert pkg.formats == {"catalogo_orbit.pdf": "libre", "OR-BL950.pdf": "archivo"}

    p1 = pkg.products[0]
    rows = {f.label: f for f in p1.fragments if f.source_type == "ficha_pdf" and f.label}
    assert rows["Capacidad"].text == "Capacidad 1.5 L" and rows["Capacidad"].doc_date == "2025-09-05"
    assert any(f.label is None and "recetario" in f.text for f in p1.fragments)   # texto citable sin etiqueta
    mails = [f for f in p1.fragments if f.source_type == "correo"]
    assert mails and mails[0].doc_id == "re_capacidad.eml" and mails[0].doc_date == "2025-09-17"
    assert p1.fragments[0].doc_id == "Hoja1!E3"                               # cita la celda real del título

    out = process_package(pkg, use_llm=False)
    r1, r2 = out.records
    assert r1.category_id == "BLD001" and r2.category_id == "BLD001"
    cap = next(a for a in r1.attributes if a.name == "capacidad_l")
    assert cap.value == 1.7 and cap.status == "corregido_por_aclaracion"   # el correo .eml corrige la ficha
    assert r1.status == "APROBADO", [x.message for x in r1.reasons]
    assert {a.name: a.value for a in r2.attributes}["potencia_w"] == 950
    assert "alta_orbit_octubre.xlsx" in r1.source_docs


def test_unknown_columns_need_mapping_and_mapping_is_reused(tmp_path):
    make_xlsx(tmp_path / "alta.xlsx", ["Prov", "Cod. art.", "Fabricante", "Ref", "Texto", "Grupo"],
              [["Orbit Tech", "OR-BL700", "Orbit", "MixPro700", "Licuadora MixPro 700", "Cocina"]])
    with pytest.raises(NeedsMapping) as e:
        load_package(tmp_path)
    need = e.value
    assert set(need.missing) == {"supplier", "sku", "model", "supplier_title"}
    assert need.proposal == {"brand": "Fabricante"}
    assert need.samples[0][1] == "OR-BL700"

    mapping = {"supplier": "Prov", "sku": "Cod. art.", "brand": "Fabricante", "model": "Ref",
               "supplier_title": "Texto", "supplier_category": "Grupo"}
    with pytest.raises(ValueError):
        excel_reader.layout_from_mapping(tmp_path / "alta.xlsx", need.sheet, need.header_row,
                                         {**mapping, "brand": "Prov"})          # misma columna dos veces
    layout = excel_reader.layout_from_mapping(tmp_path / "alta.xlsx", need.sheet, need.header_row, mapping)
    pkg = load_package(tmp_path, layout=layout)
    assert pkg.products[0].base.sku == "OR-BL700" and pkg.layout.source == "manual"
    assert any("sin ficha técnica" in w for w in pkg.warnings)

    saved = {need.signature: {"sheet": need.sheet, "mapping": mapping}}
    again = load_package(tmp_path, mappings=saved)                         # mismo formato: no vuelve a preguntar
    assert again.layout.source == "guardado"


def test_value_in_unconvertible_unit_says_so(tmp_path):
    """«Capacidad: 50 oz» no es «ninguna fuente lo indica»: el producto va a revisión con el motivo real."""
    (tmp_path / "fichas").mkdir()
    make_xlsx(tmp_path / "alta.xlsx", ["Proveedor", "SKU", "Marca", "Modelo", "Título", "Categoría"],
              [["Orbit Tech", "OR-BL800", "Orbit", "MixPro800", "Licuadora MixPro 800", "Cocina"]])
    make_pdf(tmp_path / "fichas" / "OR-BL800.pdf", ["Tipo: Licuadora", "Potencia: 800 W", "Capacidad: 50 oz",
                                                    "Velocidades: 5", "Voltaje: 120 V"])
    out = process_package(load_package(tmp_path), use_llm=False)
    r = out.records[0]
    reason = next(x for x in r.reasons if x.attribute == "capacidad_l")
    assert reason.code == "UNIDAD_SIN_CONVERSION" and "50 oz" in reason.message and "ninguna fuente" not in reason.message
    assert r.status == "REVISION_HUMANA"
    assert out.unit_gaps[0]["unit"] == "oz" and out.unit_gaps[0]["target"] == "L"
