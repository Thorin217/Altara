from altara.ingest import load_package
from altara.ingest.dates import parse_es_date


def test_package_loads_25_products_without_warnings():
    pkg = load_package()
    assert len(pkg.products) == 25
    assert pkg.warnings == []
    assert len(pkg.taxonomy) == 10 and len(pkg.rules) == 10


def test_taxonomy_read_from_excel():
    tax = load_package().taxonomy
    assert tax["MON001"].path == "Electrónica > Computación > Monitores"
    assert "puertos" in tax["MON001"].required


def test_pdf_rows_and_issue_date():
    frags = load_package().get("P011").fragments
    cap = next(f for f in frags if f.label == "Capacidad")
    assert cap.text == "Capacidad 510 L"
    assert cap.location == "bloque P011 / fila Capacidad"
    assert cap.doc_date == "2025-09-05"


def test_multiword_labels_are_kept():
    labels = {f.label for f in load_package().get("P016").fragments}
    assert "Fuente de energía" in labels


def test_email_fragments_dated_and_matched():
    p = load_package().get("P009")
    mail = [f for f in p.fragments if f.source_type == "correo"]
    assert mail and all(f.doc_date == "2025-09-17" for f in mail)
    assert p.email_matches_product is True


def test_excel_cells_are_cited():
    f = load_package().get("P013").fragments
    free = next(x for x in f if x.source_type == "excel_texto_libre")
    assert free.doc_id == "Productos_Base!H14"


def test_spanish_dates():
    assert parse_es_date("Emisión: 05-sep-2025") == "2025-09-05"
    assert parse_es_date("sin fecha") is None
