"""Plantilla de alta que Arcadia entrega al proveedor.

Las columnas usan los nombres que el lector de Excel ya reconoce, así que un paquete
armado con la plantilla entra sin pedir mapeo. Incluye la guía de llenado y, por
categoría, los datos que la ficha técnica debe traer (desde la taxonomía vigente).
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from altara.models import Category

ENDEAVOUR, CARDINAL, SOFT = "0050A0", "B0202E", "EAF1FA"

# (encabezado, obligatorio, qué poner, ejemplo, ancho)
COLUMNS = [
    ("Proveedor", True, "Nombre de tu empresa, igual en todas las filas.", "Orbit Tech", 18),
    ("SKU", True, "Tu código del producto. Debe ser único y aparecer en la ficha técnica.", "OR-BL700", 16),
    ("Marca", True, "Marca del fabricante.", "Orbit", 14),
    ("Modelo", True, "Modelo comercial, tal como aparece en la ficha.", "MixPro700", 16),
    ("Nombre del producto", True, "Nombre con el que lo vendes.", "Licuadora MixPro 700", 34),
    ("Categoría", False, "Elige de la lista (hoja «Categorías»).", "Licuadoras", 24),
    ("Descripción", False, "Texto libre: características, contenido de la caja, notas.", "Vaso de vidrio templado.", 40),
    ("Precio de lista", False, "En USD, solo el número.", 89.0, 14),
    ("Ficha técnica", False, "Nombre del PDF que adjuntas. Si lo nombras con el SKU, no hace falta llenarlo.",
     "OR-BL700.pdf", 22),
    ("Aclaración", False, "Si envías un correo con correcciones, su nombre de archivo (.txt o .eml).", "", 20),
]


def build(categories: dict[str, Category], labels: dict[str, str], company: str = "Arcadia Retail") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Productos"
    head = Font(bold=True, color="FFFFFF")
    for col, (name, req, help_, _, width) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=col, value=name)
        c.font = head
        c.fill = PatternFill("solid", fgColor=ENDEAVOUR if req else "5B6B7F")
        c.alignment = Alignment(vertical="center")
        c.comment = Comment(("Obligatorio. " if req else "Opcional. ") + help_, company)
        ws.column_dimensions[c.column_letter].width = width
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"

    leaves = sorted({cat.leaf for cat in categories.values()})
    lists = wb.create_sheet("Categorías")
    lists.append(["Categoría", "Ubicación", "La ficha técnica debe indicar", "Si los tienes, agrega"])
    for c in lists[1]:
        c.font, c.fill = head, PatternFill("solid", fgColor=ENDEAVOUR)
    for cat in sorted(categories.values(), key=lambda c: c.path):
        lists.append([cat.leaf, cat.path.replace(" > ", " › "),
                      ", ".join(labels.get(a, a) for a in cat.required),
                      ", ".join(labels.get(a, a) for a in cat.optional)])
    for col, w in zip("ABCD", (24, 44, 60, 50)):
        lists.column_dimensions[col].width = w
    for row in lists.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    lists.freeze_panes = "A2"

    if leaves:
        dv = DataValidation(type="list", formula1=f"='Categorías'!$A$2:$A${len(leaves) + 1}", allow_blank=True,
                            showErrorMessage=False)
        ws.add_data_validation(dv)
        dv.add("F2:F2000")
    price = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                           error="Escribe solo el número, en USD.", errorTitle="Precio")
    ws.add_data_validation(price)
    price.add("H2:H2000")

    guide = wb.create_sheet("Cómo llenarla")
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 14
    guide.column_dimensions["C"].width = 70
    guide.column_dimensions["D"].width = 26
    title = guide.cell(row=1, column=1, value=f"Alta de productos · {company}")
    title.font = Font(bold=True, size=14, color=CARDINAL)
    steps = [
        "1. Llena la hoja «Productos»: una fila por producto, sin celdas combinadas ni filas vacías en medio.",
        "2. Adjunta la ficha técnica de cada producto en PDF (con texto, no escaneada). Lo ideal: nombrarla con el SKU.",
        "3. Revisa en la hoja «Categorías» qué datos debe traer la ficha según el tipo de producto.",
        "4. Si corriges un dato después, envía un correo que mencione el SKU o el modelo y el valor correcto.",
        "5. Envía todo junto (Excel + PDF + correos), sueltos o en un .zip.",
    ]
    for i, s in enumerate(steps, start=3):
        guide.cell(row=i, column=1, value=s)
    r = len(steps) + 4
    for col, h in enumerate(["Columna", "¿Obligatoria?", "Qué poner", "Ejemplo"], start=1):
        c = guide.cell(row=r, column=col, value=h)
        c.font, c.fill = head, PatternFill("solid", fgColor=ENDEAVOUR)
    for i, (name, req, help_, example, _) in enumerate(COLUMNS, start=r + 1):
        guide.cell(row=i, column=1, value=name).font = Font(bold=True)
        guide.cell(row=i, column=2, value="Sí" if req else "No")
        guide.cell(row=i, column=3, value=help_).alignment = Alignment(wrap_text=True)
        guide.cell(row=i, column=4, value=example)
        if req:
            for col in range(1, 5):
                guide.cell(row=i, column=col).fill = PatternFill("solid", fgColor=SOFT)
    note = r + len(COLUMNS) + 2
    guide.cell(row=note, column=1, value=(
        "Altara no completa datos que no vengan en tus documentos: si falta un dato obligatorio, "
        "el producto queda en revisión y te lo pediremos.")).font = Font(italic=True, color="5B6B7F")

    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
