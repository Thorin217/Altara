import io
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from altara import config


@pytest.fixture()
def client(tmp_path, monkeypatch, request):
    from altara.db import schema
    if getattr(request, "param", None) == "limpio":
        monkeypatch.setenv("ALTARA_SAMPLE_PACKAGE", "0")

    real_path = config.path

    def path(key):   # salidas y cargas de los tests van a una carpeta temporal
        return tmp_path / key if key in ("output", "cache") else real_path(key)

    monkeypatch.setattr(config, "path", path)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("ALTARA_ADMIN_EMAIL", "ana@arcadia.example")
    monkeypatch.setenv("ALTARA_ADMIN_PASSWORD", "clave-segura-123")
    monkeypatch.setenv("ALTARA_ADMIN_NAME", "Ana Pérez")
    schema.reset()
    from altara.api.main import app

    with TestClient(app) as c:      # dispara lifespan → crea el administrador
        yield c
    schema.reset()
    config.set_overlay(None)        # la taxonomía administrada no pasa a otros tests


def login(c, password="clave-segura-123"):
    return c.post("/api/auth/login", json={"email": "ANA@arcadia.example", "password": password})


def test_requires_session(client):
    assert client.get("/api/health").json()["ok"] is True
    assert client.get("/api/taxonomy").status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_login_logout(client):
    assert login(client, "mala").status_code == 401
    r = login(client)
    assert r.status_code == 200 and r.json()["name"] == "Ana Pérez"
    assert client.get("/api/auth/me").json()["email"] == "ana@arcadia.example"
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_tampered_cookie_rejected(client):
    login(client)
    token = client.cookies.get("altara_session")
    payload, sig = token.rsplit(".", 1)
    client.cookies.clear()
    client.cookies.set("altara_session", f"{payload}.{'A' * len(sig)}")      # firma alterada
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.clear()
    client.cookies.set("altara_session", token)                              # la original sigue valiendo
    assert client.get("/api/auth/me").status_code == 200


def test_catalog_endpoints(client):
    login(client)
    assert client.get("/api/records").status_code == 404          # sin corridas todavía
    first = client.get("/api/catalog/products", params={"size": 10}).json()
    assert first["total"] == 25 and len(first["items"]) == 10 and first["pages"] == 3
    assert client.get("/api/catalog/products", params={"q": "mixpro"}).json()["total"] == 1
    p = client.get("/api/catalog/products/P009").json()
    assert any(f["source_type"] == "correo" for f in p["fragments"])
    tax = client.get("/api/taxonomy").json()
    assert len(tax) == 10
    ref = client.get("/api/taxonomy/REF001").json()
    assert "eficiencia_energetica" in ref["response_schema"]["properties"]
    rules = client.get("/api/rules").json()
    assert {r["rule_id"] for r in rules} == {f"R{i:02d}" for i in range(1, 11)}
    assert "110 y 120 V" in next(r for r in rules if r["rule_id"] == "R08")["application"]
    pkg = client.get("/api/package").json()
    assert pkg["products"] == 25 and any(f["kind"] == "Ficha técnica" for f in pkg["files"])



def wait(client, run_id, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["state"] in ("done", "failed"):
            return run
        time.sleep(0.2)
    raise AssertionError("el procesamiento no terminó")


def test_process_review_and_rules(client):
    login(client)
    run = client.post("/api/runs", json={"mode": "no-llm"}).json()
    done = wait(client, run["id"])
    assert done["state"] == "done", done["error"]
    ev = done["summary"]["evaluation"]
    assert ev["status_hits"] == 25 and ev["false_approvals"] == 0

    queue = client.get("/api/records", params={"status": "REVISION_HUMANA", "size": 5}).json()
    assert queue["total"] == 9 and len(queue["items"]) == 5 and queue["facets"]["pending"] == 9
    rec = client.get("/api/records/P013").json()
    assert rec["status"] == "REVISION_HUMANA" and rec["queue"]["total"] == 9
    after = client.post("/api/records/P013/decision",
                        json={"decision": "aprobar", "chosen_values": {"eficiencia_energética": "A++"}}).json()
    assert after["human_decision"]["user"] == "Ana Pérez"
    assert client.get("/api/records", params={"decision": "pendiente"}).json()["total"] == 8

    # El administrador desactiva R08: en la siguiente corrida P020 se aprueba y deja nota.
    assert client.patch("/api/rules/R03", json={"active": False}).status_code == 400   # bloqueada
    assert client.patch("/api/rules/R08", json={"params": {"v_min": 130, "v_max": 110}}).status_code == 400
    r08 = client.patch("/api/rules/R08", json={"active": False}).json()
    assert r08["active"] is False and r08["updated_by"] == "Ana Pérez"
    assert client.get("/api/rules/R08/history").json()[0]["change"] == "Desactivó la regla."
    done = wait(client, client.post("/api/runs", json={"mode": "no-llm"}).json()["id"])
    p020 = client.get("/api/records/P020").json()
    assert p020["status"] == "APROBADO" and any(n.startswith("R08 desactivada") for n in p020["notes"])


def test_only_admin_edits_rules(client):
    from altara import auth

    auth.create_user("revisor@arcadia.example", "Rita Revisora", "otra-clave-123")
    client.post("/api/auth/login", json={"email": "revisor@arcadia.example", "password": "otra-clave-123"})
    assert client.patch("/api/rules/R02", json={"params": {"title_max_chars": 80}}).status_code == 403


def test_upload_zip_package(client):
    login(client)
    src = config.path("input")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in src.rglob("*"):
            if f.is_file():
                z.write(f, f"paquete/{f.relative_to(src)}")
    r = client.post("/api/packages", files=[("files", ("paquete.zip", buf.getvalue(), "application/zip"))],
                    data={"name": "Paquete de prueba"})
    assert r.status_code == 201, r.text
    pkg = r.json()
    assert pkg["products"] == 25 and len(pkg["files"]) == 11
    bad = client.post("/api/packages", files=[("files", ("nota.docx", b"x", "application/octet-stream"))])
    assert bad.status_code == 400 and "Formato no admitido" in bad.json()["detail"]
    assert client.get("/api/packages").json()["total"] == 2


def run_base(client):
    r = client.post("/api/runs", json={"package_id": 1, "mode": "no-llm"})
    assert r.status_code == 202, r.text
    return wait(client, r.json()["id"])


def test_suppliers_score_maps_and_supervision(client):
    login(client)
    run_base(client)
    page = client.get("/api/suppliers").json()
    assert page["total"] == 5 and sum(page["facets"].values()) == 5
    nexa = next(s for s in page["items"] if s["name"] == "Nexa Electronics")
    assert nexa["products"] == 5 and nexa["level"] in ("A", "B", "C") and 0 <= nexa["index"] <= 100

    # Equivalencia confirmada: «Accesorios» de Nexa es Audífonos (antes contaba como reclasificación).
    detail = client.get(f"/api/suppliers/{nexa['id']}").json()
    assert any(u["supplier_category"] == "Accesorios" for u in detail["unmapped"])
    assert client.get("/api/records/P005").json()["category_changed"] is True
    r = client.post("/api/supplier-categories", json={"supplier": "Nexa Electronics",
                                                      "supplier_category": "Accesorios", "category_id": "AUD001"})
    assert r.status_code == 200 and r.json()["source"] == "manual"
    assert client.post("/api/supplier-categories", json={"supplier": "Nexa Electronics", "supplier_category": "X",
                                                         "category_id": "NOPE"}).status_code == 400

    # Revisión completa del proveedor
    assert client.patch(f"/api/suppliers/{nexa['id']}", json={"policy": "inventada"}).status_code == 400
    assert client.patch(f"/api/suppliers/{nexa['id']}", json={"policy": "revisar_todo"}).json()["supervision"]
    run_base(client)
    assert client.get("/api/records/P005").json()["category_changed"] is False
    assert client.get("/api/records/P007").json()["category_changed"] is True   # otro proveedor, sin equivalencia
    p001 = client.get("/api/records/P001").json()
    assert p001["status"] == "REVISION_HUMANA"
    assert any(x["code"] == "PROVEEDOR_EN_OBSERVACION" for x in p001["reasons"])
    others = client.get("/api/records", params={"supplier": "Orbit Tech", "size": 100}).json()["items"]
    assert not any(any(x["code"] == "PROVEEDOR_EN_OBSERVACION" for x in o["reasons"]) for o in others)
    hist = client.get(f"/api/suppliers/{nexa['id']}").json()["history"]
    assert len(hist) == 2

    # Umbrales: validación
    assert client.put("/api/suppliers/settings", json={"level_a": 50, "level_b": 70}).status_code == 400
    assert client.put("/api/suppliers/settings", json={"level_a": 90, "review_level_c": True}).json()["level_a"] == 90


def test_custom_rules_preview_and_effect(client):
    login(client)
    run_base(client)
    cat = client.get("/api/rules/catalog").json()
    assert any(a["name"] == "potencia_w" for a in cat["attributes"]) and "rango" in cat["kinds"]

    rule = {"kind": "rango", "topic": "Licuadoras potentes", "text": "Solo licuadoras de 800 W o más.",
            "effect": "bloquea", "config": {"attribute": "potencia_w", "min": 800, "categories": ["BLD001"]}}
    prev = client.post("/api/rules/preview", json=rule).json()
    assert prev["in_scope"] == 3 and [h["product_id"] for h in prev["hits"]] == ["P009"]
    assert prev["newly_blocked"] == 1

    bad = [{**rule, "config": {"attribute": "material_vaso", "min": 1}},          # no numérico
           {**rule, "config": {"attribute": "potencia_w"}},                       # sin límites
           {**rule, "config": {"attribute": "potencia_w", "min": 5, "categories": ["NOPE"]}},
           {"kind": "ia", "topic": "x", "text": "x", "effect": "informa", "config": {"instruction": "Sin exageraciones en el texto"}}]
    for b in bad:
        assert client.post("/api/rules", json=b).status_code == 400

    created = client.post("/api/rules", json=rule)
    assert created.status_code == 201
    rid = created.json()["rule_id"]
    assert rid == "R11" and "potencia" in created.json()["application"].lower()
    words = client.post("/api/rules", json={"kind": "prohibidas", "topic": "Sin «BT»", "text": "No usar la sigla BT.",
                                            "effect": "informa", "config": {"words": ["BT"], "fields": ["proveedor"]}}).json()

    run_base(client)
    p009 = client.get("/api/records/P009").json()
    assert p009["status"] == "REVISION_HUMANA"
    assert any(x["code"] == "REGLA_PERSONALIZADA" and x["rule"] == rid for x in p009["reasons"])
    assert client.get("/api/records/P010").json()["status"] == "APROBADO"
    p005 = client.get("/api/records/P005").json()     # «Headphones H220 Azul BT»: solo informa
    assert p005["status"] == "APROBADO" and any(words["rule_id"] in n for n in p005["notes"])

    # desactivar, editar, eliminar
    assert client.patch(f"/api/rules/{rid}", json={"active": False}).json()["active"] is False
    edited = client.put(f"/api/rules/{rid}", json={**rule, "effect": "informa"}).json()
    assert edited["effect"] == "informa"
    assert client.put("/api/rules/R05", json=rule).status_code == 400          # base: no se reconfigura
    assert client.delete("/api/rules/R05").status_code == 400
    assert client.delete(f"/api/rules/{rid}").json()["ok"]
    assert all(r["rule_id"] != rid for r in client.get("/api/rules").json())
    assert any("Eliminó" in c["change"] for c in client.get(f"/api/rules/{rid}/history").json())


def test_upload_with_unknown_columns_asks_for_mapping_once(client, monkeypatch, tmp_path):
    from tests.test_formats import make_xlsx
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    login(client)
    make_xlsx(tmp_path / "alta.xlsx", ["Prov", "Cod. art.", "Fabricante", "Ref", "Texto", "Grupo"],
              [["Orbit Tech", "OR-BL700", "Orbit", "MixPro700", "Licuadora MixPro 700 700 W", "Cocina"]])
    data = (tmp_path / "alta.xlsx").read_bytes()
    up = lambda: client.post("/api/packages", files=[("files", ("alta.xlsx", data, "application/octet-stream"))])  # noqa: E731
    r = up()
    assert r.status_code == 422
    need = r.json()["detail"]
    assert need["code"] == "needs_mapping" and need["proposal"] == {"brand": "Fabricante"}
    assert "sku" in need["missing"] and need["samples"][0][1] == "OR-BL700"

    mapping = {"supplier": "Prov", "sku": "Cod. art.", "brand": "Fabricante", "model": "Ref", "supplier_title": "Texto"}
    bad = client.post("/api/packages/mapping", json={"token": need["token"], "mapping": {"sku": "Cod. art."}})
    assert bad.status_code == 400 and "Falta asociar" in bad.json()["detail"]
    ok = client.post("/api/packages/mapping", json={"token": need["token"], "mapping": mapping, "name": "Orbit octubre"})
    assert ok.status_code == 201, ok.text
    assert ok.json()["products"] == 1 and ok.json()["name"] == "Orbit octubre"
    again = client.post("/api/packages/mapping", json={"token": need["token"], "mapping": mapping})
    assert again.status_code == 400                                       # ya confirmado

    r2 = up()                                                            # mismo formato: ya no pregunta
    assert r2.status_code == 201, r2.text
    formats = client.get("/api/formats").json()
    assert len(formats) == 1 and {"field": "SKU del proveedor", "header": "Cod. art."} in formats[0]["columns"]

    run = client.post("/api/runs", json={"package_id": r2.json()["id"], "mode": "no-llm"}).json()
    done = wait(client, run["id"])
    assert done["state"] == "done", done["error"]


def test_taxonomy_is_editable_and_drives_processing(client):
    login(client)
    tax = client.get("/api/taxonomy/manage").json()
    assert len(tax["categories"]) == 10 and any(a["name"] == "potencia_w" for a in tax["attributes"])
    bld = next(c for c in tax["categories"] if c["category_id"] == "BLD001")

    assert client.post("/api/taxonomy/attributes", json={"label": "Peso", "type": "número"}).status_code == 400  # sin unidad
    attr = client.post("/api/taxonomy/attributes", json={"label": "Garantía", "type": "texto",
                                                         "aliases": ["Garantía"], "keywords": ["garantía"]})
    assert attr.status_code == 201 and attr.json()["name"] == "garantía"

    body = {k: bld[k] for k in ("levels", "required", "optional", "strong", "weak", "supplier_aliases",
                                "title_type", "title_differentiator")}
    assert client.put("/api/taxonomy/categories/BLD001", json={**body, "required": ["no_existe"]}).status_code == 400
    r = client.put("/api/taxonomy/categories/BLD001", json={**body, "required": body["required"] + ["garantía"]})
    assert r.status_code == 200 and "garantía" in r.json()["required"]
    tpl = client.get("/api/taxonomy/BLD001").json()
    assert any(a["name"] == "garantía" and a["required"] for a in tpl["attributes"])

    run = client.post("/api/runs", json={"package_id": 1, "mode": "no-llm"}).json()
    wait(client, run["id"])
    p009 = client.get("/api/records/P009").json()
    assert p009["status"] == "REVISION_HUMANA" and "garantía" in p009["missing_required"]

    new = client.post("/api/taxonomy/categories", json={
        "levels": ["Hogar", "Cocina", "Freidoras de aire"], "required": ["potencia_w", "capacidad_l"],
        "strong": ["freidora de aire", "air fryer"], "title_type": "Freidora de aire"})
    assert new.status_code == 201 and new.json()["category_id"].startswith("FRE")
    cid = new.json()["category_id"]
    assert any(c["category_id"] == cid for c in client.get("/api/taxonomy").json())
    assert client.patch(f"/api/taxonomy/categories/{cid}", json={"active": False}).json()["active"] is False
    assert all(c["category_id"] != cid for c in client.get("/api/taxonomy").json())
    assert client.post("/api/taxonomy/categories", json={"levels": ["X"], "required": ["potencia_w"]}).status_code == 400


def test_unit_without_conversion_is_proposed_then_approved(client, tmp_path):
    from tests.test_formats import make_pdf, make_xlsx
    login(client)
    make_xlsx(tmp_path / "alta.xlsx", ["Proveedor", "SKU", "Marca", "Modelo", "Título", "Categoría"],
              [["Orbit Tech", "OR-BL860", "Orbit", "MixPro860", "Licuadora MixPro 860", "Cocina"]])
    make_pdf(tmp_path / "OR-BL860.pdf", ["Tipo: Licuadora", "Potencia: 1.2 kilovatios", "Capacidad: 60 oz",
                                         "Velocidades: 5", "Voltaje: 120 V"])
    up = client.post("/api/packages", files=[("files", (f.name, f.read_bytes(), "application/octet-stream"))
                                             for f in (tmp_path / "alta.xlsx", tmp_path / "OR-BL860.pdf")])
    assert up.status_code == 201, up.text
    pid = up.json()["id"]

    def process():
        run = client.post("/api/runs", json={"package_id": pid, "mode": "no-llm"}).json()
        wait(client, run["id"])
        return client.get("/api/records/F002").json()

    rec = process()
    reason = next(x for x in rec["reasons"] if x["attribute"] == "capacidad_l")
    assert rec["status"] == "REVISION_HUMANA" and reason["code"] == "UNIDAD_SIN_CONVERSION" and "«60 oz»" in reason["message"]
    power = next(a for a in rec["attributes"] if a["name"] == "potencia_w")
    assert power["value"] == 1200 and power["conversion"] == "1.2 kW × 1000 = 1200 W"   # kW → W viene incluida

    units = client.get("/api/units").json()
    prop = next(p for p in units["proposals"] if (p["from_unit"], p["to_unit"]) == ("oz", "L"))
    assert prop["source"] == "sistema" and prop["factor"] == 0 and prop["example"]["product_id"] == "F002"   # sin IA: sin factor
    assert client.put(f"/api/conversions/{prop['id']}", json={"factor": 0}).status_code == 400
    ok = client.put(f"/api/conversions/{prop['id']}", json={"factor": 0.0295735})
    assert ok.status_code == 200 and ok.json()["status"] == "activa" and ok.json()["approved_by"]

    rec = process()
    cap = next(a for a in rec["attributes"] if a["name"] == "capacidad_l")
    assert rec["status"] == "APROBADO", rec["reasons"]
    assert cap["value"] == 1.77 and cap["source_value"] == "60 oz" and cap["conversion"].startswith("60 oz × 0.0295735")
    assert not client.get("/api/units").json()["proposals"]


@pytest.mark.parametrize("client", ["limpio"], indirect=True)
def test_clean_install_starts_without_packages(client):
    """Producción: sin paquete de ejemplo registrado; taxonomía y reglas del caso igual quedan sembradas."""
    login(client)
    assert client.get("/api/packages").json()["total"] == 0
    assert client.get("/api/package").status_code == 404
    for url in ("/api/metrics", "/api/catalog/products", "/api/suppliers", "/api/runs"):
        r = client.get(url)
        assert r.status_code == 200, (url, r.text)
    assert len(client.get("/api/taxonomy").json()) == 10
    assert len(client.get("/api/rules").json()) == 10
    assert client.post("/api/runs", json={"mode": "no-llm"}).status_code == 400


def test_reviewer_fills_missing_value_with_audit_trail(client):
    login(client)
    run_base(client)
    p008 = client.get("/api/records/P008").json()
    missing = p008["missing_required"][0]
    bad = client.post("/api/records/P008/decision", json={"decision": "editar",
                      "filled_values": {missing: {"value": "2 HDMI", "source": "otro"}}})
    assert bad.status_code == 400                                   # «otra fuente» exige explicar
    assert client.post("/api/records/P008/decision", json={"decision": "editar",
                       "filled_values": {"potencia_w": {"value": "1", "source": "correo"}}}).status_code == 400
    r = client.post("/api/records/P008/decision", json={"decision": "editar", "comment": "Confirmado",
                    "filled_values": {missing: {"value": "2 HDMI", "source": "correo", "note": "Respuesta del 3/12"}}})
    assert r.status_code == 200
    client.post("/api/records/P008/decision", json={"decision": "aprobar"})
    rec = client.get("/api/records/P008").json()
    assert rec["filled_values"][missing]["value"] == "2 HDMI" and rec["filled_values"][missing]["user"]
    assert [h["decision"] for h in rec["history"]] == ["aprobar", "editar"]
    assert rec["history"][1]["filled_values"][missing]["source_label"] == "Correo del proveedor"


def test_supplier_template_round_trip(client, tmp_path):
    """La plantilla que se descarga, llenada por el proveedor, entra sin pedir mapeo y sin reclasificar."""
    import io as _io
    from openpyxl import load_workbook
    from tests.test_formats import make_pdf
    login(client)
    r = client.get("/api/supplier-template")
    assert r.status_code == 200 and "Plantilla_alta_productos.xlsx" in r.headers["content-disposition"]
    wb = load_workbook(_io.BytesIO(r.content))
    assert wb.sheetnames == ["Productos", "Categorías", "Cómo llenarla"]
    cats = [row[0].value for row in wb["Categorías"].iter_rows(min_row=2)]
    assert "Licuadoras" in cats and len(cats) == 10
    wb["Productos"].append(["Orbit Tech", "OR-BL990", "Orbit", "MixPro990", "Licuadora MixPro 990", "Licuadoras",
                            "", 99, "", ""])
    buf = _io.BytesIO()
    wb.save(buf)
    pdf = tmp_path / "OR-BL990.pdf"
    make_pdf(pdf, ["Tipo: Licuadora", "Potencia: 990 W", "Capacidad: 1.8 L", "Velocidades: 5", "Voltaje: 120 V"])
    up = client.post("/api/packages", files=[("files", ("alta.xlsx", buf.getvalue(), "application/octet-stream")),
                                             ("files", ("OR-BL990.pdf", pdf.read_bytes(), "application/pdf"))])
    assert up.status_code == 201, up.text
    run = client.post("/api/runs", json={"package_id": up.json()["id"], "mode": "no-llm"}).json()
    wait(client, run["id"])
    rec = client.get("/api/records/F002").json()
    assert rec["category_id"] == "BLD001" and not rec["category_changed"] and rec["status"] == "APROBADO", rec["reasons"]


def test_documents_arriving_later_are_added_and_decisions_kept(client, tmp_path):
    """El Excel llega primero; la ficha de un producto llega después. Se agrega al paquete, se reprocesa y
    los demás productos conservan su bitácora."""
    from tests.test_formats import make_pdf, make_xlsx
    login(client)
    make_xlsx(tmp_path / "alta.xlsx", ["Proveedor", "SKU", "Marca", "Modelo", "Nombre del producto", "Categoría"],
              [["Orbit Tech", "OR-BL810", "Orbit", "MixPro810", "Licuadora MixPro 810", "Licuadoras"],
               ["Orbit Tech", "OR-BL820", "Orbit", "MixPro820", "Licuadora MixPro 820", "Licuadoras"]])
    make_pdf(tmp_path / "OR-BL810.pdf", ["Tipo: Licuadora", "Potencia: 810 W", "Capacidad: 1.5 L", "Velocidades: 5",
                                         "Voltaje: 120 V"])
    up = client.post("/api/packages", files=[("files", ("alta.xlsx", (tmp_path / "alta.xlsx").read_bytes(), "x")),
                                             ("files", ("OR-BL810.pdf", (tmp_path / "OR-BL810.pdf").read_bytes(), "x"))])
    pid = up.json()["id"]
    wait(client, client.post("/api/runs", json={"package_id": pid, "mode": "no-llm"}).json()["id"])
    assert client.get("/api/records/F003").json()["status"] == "REVISION_HUMANA"     # sin ficha
    client.post("/api/records/F002/decision", json={"decision": "aprobar", "comment": "OK"})

    bad = client.post(f"/api/packages/{pid}/files", files=[("files", ("otro.xlsx", b"x", "x"))])
    assert bad.status_code == 400 and "paquete nuevo" in bad.json()["detail"]
    make_pdf(tmp_path / "ajena.pdf", ["Tipo: Licuadora", "Potencia: 500 W"])
    assert client.post(f"/api/packages/{pid}/files",
                       files=[("files", ("ajena.pdf", (tmp_path / "ajena.pdf").read_bytes(), "x"))]).status_code == 400

    make_pdf(tmp_path / "OR-BL820.pdf", ["Tipo: Licuadora", "Potencia: 820 W", "Capacidad: 1.8 L", "Velocidades: 6",
                                         "Voltaje: 120 V"])
    r = client.post(f"/api/packages/{pid}/files",
                    files=[("files", ("OR-BL820.pdf", (tmp_path / "OR-BL820.pdf").read_bytes(), "x"))])
    assert r.status_code == 200 and r.json()["affected"] == ["F003"] and r.json()["package"]["history"][0]["files"] == ["OR-BL820.pdf"]
    run = client.post("/api/runs", json={"package_id": pid, "mode": "no-llm", "keep_decisions": True}).json()
    wait(client, run["id"])
    assert client.get("/api/records/F003").json()["status"] == "APROBADO"
    kept = client.get("/api/records/F002").json()
    assert kept["human_decision"]["decision"] == "aprobar" and kept["history"][0]["comment"] == "OK"
