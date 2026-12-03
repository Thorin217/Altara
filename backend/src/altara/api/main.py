"""API HTTP que consume el frontend. Todo bajo /api (nginx enruta ese prefijo aquí).

Todas las rutas, salvo /api/health y /api/auth/login, exigen una sesión iniciada.
Cambiar reglas exige rol de administrador.
"""
from __future__ import annotations

import math
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

from altara import auth, config, jobs, packages
from altara import suppliers as sup
from altara.db import store
from altara.db.schema import User
from altara.ingest import Package, load_package
from altara.llm.client import LLMClient, LLMUnavailable
from altara.models import HumanDecision
from altara.normalize import fold
from altara.rules import application
from altara.rules import custom as custom_rules
from altara.rules.settings import LOCKED, PARAMETERS
from altara.templates import response_schema, template_for


@asynccontextmanager
async def lifespan(_: FastAPI):
    auth.ensure_admin()
    store.fail_stale_runs()
    try:
        store.ensure_taxonomy()
        store.ensure_units()
        store.apply_taxonomy()
    except Exception:   # sin paquete de referencia montado: se usa la taxonomía de cada paquete
        pass
    try:
        reference = store.ensure_sample_package().path if store.sample_enabled() else str(config.path("input"))
        store.ensure_rules(_load(reference).rules)
    except Exception:   # sin paquete de ejemplo montado: las reglas se siembran con la primera carga
        pass
    yield


app = FastAPI(title="Altara · Alta inteligente de productos", version="0.3.0",
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None, lifespan=lifespan)
public = APIRouter(prefix="/api")
api = APIRouter(prefix="/api", dependencies=[Depends(auth.current_user)])


@lru_cache(maxsize=8)
def _load(path: str) -> Package:
    return packages.open_package(Path(path))


def active() -> tuple[int, Package]:
    row = store.active_package()
    if row is None:      # aún no se cargó ningún paquete
        return 0, Package(products=[], taxonomy=store.master_taxonomy(), rules=[], warnings=[])
    return row.id, _load(row.path)


def page(items: list, page: int, page_size: int, **extra) -> dict:
    total = len(items)
    pages = max(1, math.ceil(total / page_size))
    page = min(max(1, page), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size,
            "pages": pages, **extra}


PageQ = Query(1, ge=1)
SizeQ = Query(20, ge=5, le=100)


def _matches(q: str | None, *fields) -> bool:
    if not q:
        return True
    needle = fold(q)
    return any(needle in fold(str(f or "")) for f in fields)


# ---------------------------------------------------------------- públicas
@public.get("/health")
def health():
    return {"ok": True}


class LoginIn(BaseModel):
    email: str
    password: str
    remember: bool = False


@public.post("/auth/login")
def login(body: LoginIn, response: Response):
    user = auth.authenticate(body.email, body.password)
    if user is None:
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    ttl = auth.REMEMBER_TTL if body.remember else auth.SESSION_TTL
    response.set_cookie(
        auth.COOKIE, auth.make_token(user.id, ttl), max_age=ttl if body.remember else None,
        httponly=True, samesite="lax", secure=os.environ.get("ALTARA_COOKIE_SECURE", "0") == "1", path="/",
    )
    return auth.public(user)


@public.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


# ------------------------------------------------------------- con sesión
@api.get("/auth/me")
def me(user: User = Depends(auth.current_user)):
    return auth.public(user)


@api.get("/settings")
def settings():
    llm = LLMClient()
    return {"llm_available": llm.enabled, "llm_model": llm.model_for("extraction") if llm.enabled else None}


# ---------------------------------------------------------------- paquetes
def _package_out(row, with_files: bool = True) -> dict:
    out = {"id": row.id, "name": row.name, "origin": row.origin, "uploaded_by": row.uploaded_by,
           "created_at": row.created_at, "products": row.products, "suppliers": row.suppliers,
           "warnings": row.warnings, "history": row.history or []}
    if with_files:
        out["files"] = row.files
    return out


def _refresh_summary(row) -> None:
    """El paquete de ejemplo se registra sin resumen: se calcula la primera vez que se consulta."""
    if row.files:
        return
    pkg = _load(row.path)
    store.update_package_summary(row.id, len(pkg.products), sorted({p.base.supplier for p in pkg.products}),
                                 pkg.warnings, packages.describe_files(pkg, Path(row.path)))


@api.get("/package")
def package_overview():
    row = store.active_package()
    if row is None:
        raise HTTPException(404, "Aún no hay paquetes cargados.")
    _refresh_summary(row)
    return _package_out(store.get_package(row.id))


@api.get("/packages")
def list_packages(p: int = PageQ, size: int = SizeQ):
    rows = store.list_packages()
    for r in rows:
        _refresh_summary(r)
    runs, _ = store.list_runs(limit=500)
    last: dict[int, dict] = {}
    for run in runs:   # más reciente primero
        if run.package_id and run.package_id not in last:
            last[run.package_id] = _run_out(run)
    active_row = store.active_package()
    active_id = active_row.id if active_row else None
    items = [{**_package_out(store.get_package(r.id), with_files=False), "last_run": last.get(r.id),
              "active": r.id == active_id} for r in rows]
    return page(items, p, size)


@api.post("/packages", status_code=201)
async def upload_package(files: list[UploadFile] = File(...), name: str = Form(""),
                         user: User = Depends(auth.current_user)):
    incoming = [packages.Incoming(f.filename or "", await f.read()) for f in files]
    try:
        folder, pkg = packages.save_upload(incoming)
    except packages.PackageError as e:
        raise HTTPException(400, str(e))
    except packages.PackageNeedsMapping as e:
        raise HTTPException(422, _mapping_request(e))
    return _register(folder, pkg, name, user)


def _mapping_request(e) -> dict:
    """Lo que necesita la interfaz para pedir que se asocien las columnas, con la propuesta de la IA."""
    from altara.ingest import excel_reader, mapping_ai
    need = e.need
    proposal, by_ai = dict(need.proposal), False
    llm = LLMClient()
    if llm.enabled:
        try:
            ai, _ = mapping_ai.propose(need.headers, need.samples, llm)
            for k, v in ai.items():
                if k not in proposal and v not in proposal.values():
                    proposal[k] = v
                    by_ai = True
        except Exception:
            pass
    return {"code": "needs_mapping", "message": str(need), "token": e.token, "sheet": need.sheet,
            "headers": [h for h in need.headers if h], "samples": need.samples, "proposal": proposal,
            "proposed_by_ai": by_ai, "missing": need.missing,
            "fields": [{"key": k, "label": label, "required": req} for k, label, req, _ in excel_reader.FIELDS]}


class MappingIn(BaseModel):
    token: str
    name: str = ""
    mapping: dict[str, str | None]


@api.post("/packages/mapping", status_code=201)
def confirm_mapping(body: MappingIn, user: User = Depends(auth.current_user)):
    try:
        folder, pkg = packages.confirm_mapping(body.token, {k: v for k, v in body.mapping.items() if v}, user.name)
    except packages.PackageError as e:
        raise HTTPException(400, str(e))
    _load.cache_clear()
    return _register(folder, pkg, body.name, user)


@api.get("/formats")
def list_formats():
    from altara.ingest.excel_reader import FIELD_LABELS
    return [{"id": m.id, "sheet": m.sheet, "created_by": m.created_by, "created_at": m.created_at,
             "columns": [{"field": FIELD_LABELS.get(k, k), "header": h} for k, h in m.mapping.items()]}
            for m in store.list_column_mappings()]


@api.delete("/formats/{mapping_id}")
def delete_format(mapping_id: int, _: User = Depends(auth.require_admin)):
    try:
        store.delete_column_mapping(mapping_id)
    except KeyError:
        raise HTTPException(404, "Formato no encontrado")
    _load.cache_clear()
    return {"ok": True}


def _register(folder, pkg, name: str, user) -> dict:
    suppliers = sorted({p.base.supplier for p in pkg.products})
    label = name.strip() or f"{', '.join(suppliers[:2])}{'…' if len(suppliers) > 2 else ''} · " \
                            f"{datetime.now().strftime('%d-%m-%Y %H:%M')}"
    row = store.create_package(label[:160], folder, user.name, packages.describe_files(pkg, folder),
                               len(pkg.products), suppliers, pkg.warnings)
    store.ensure_rules(pkg.rules)
    return _package_out(row)


@api.post("/packages/{package_id}/files")
async def add_package_files(package_id: int, files: list[UploadFile] = File(...),
                            user: User = Depends(auth.current_user)):
    """Documentos que llegaron después (ficha, corrección): se suman al paquete; luego se reprocesa
    conservando las decisiones de los productos que no cambiaron."""
    row = store.get_package(package_id)
    if row is None:
        raise HTTPException(404, "Ese paquete no existe.")
    incoming = [packages.Incoming(f.filename or "", await f.read()) for f in files]
    try:
        added, affected, pkg = packages.add_files(Path(row.path), incoming)
    except packages.PackageError as e:
        raise HTTPException(400, str(e))
    _load.cache_clear()
    store.update_package_summary(row.id, len(pkg.products), sorted({p.base.supplier for p in pkg.products}),
                                 pkg.warnings, packages.describe_files(pkg, Path(row.path)))
    store.add_package_event(row.id, {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                     "user": user.name, "files": added, "products": sorted(affected)})
    return {"added": added, "affected": sorted(affected),
            "warnings": [w for w in pkg.warnings if any(n in w for n in added)],
            "package": _package_out(store.get_package(row.id))}


@api.get("/packages/{package_id}")
def get_package(package_id: int):
    row = store.get_package(package_id)
    if row is None:
        raise HTTPException(404, "Ese paquete no existe.")
    _refresh_summary(row)
    return _package_out(store.get_package(package_id))


# ---------------------------------------------------------------- corridas
def _run_out(r) -> dict:
    return {"id": r.id, "package_id": r.package_id, "mode": r.mode, "model": r.model, "state": r.state,
            "done": r.done, "total": r.total, "current": r.current, "error": r.error,
            "started_by": r.started_by, "started_at": r.started_at, "finished_at": r.finished_at,
            "summary": {k: v for k, v in (r.summary or {}).items() if k not in ("rules",)}}


class RunIn(BaseModel):
    package_id: int | None = None
    mode: str = "no-llm"
    keep_decisions: bool = False      # tras agregar documentos: conservar la bitácora de lo que no cambió


@api.post("/runs", status_code=202)
def start_run(body: RunIn, user: User = Depends(auth.current_user)):
    package_id = body.package_id or getattr(store.active_package(), "id", None)
    if package_id is None:
        raise HTTPException(400, "Primero carga un paquete.")
    carry = None
    if body.keep_decisions and (prev := store.last_done_run(package_id)):
        row = store.get_package(package_id)
        since = prev.started_at.isoformat() if prev.started_at else ""
        changed = {p for e in (row.history or []) if e["ts"] >= since[:19] for p in e["products"]}
        carry = (prev.id, changed)
    try:
        run_id = jobs.start(package_id, use_llm=body.mode == "llm", user=user.name, carry=carry)
    except jobs.Busy as e:
        raise HTTPException(409, str(e))
    except LLMUnavailable:
        raise HTTPException(400, "La IA no está configurada en este servidor. Procesa sin IA.")
    except KeyError:
        raise HTTPException(404, "Ese paquete no existe.")
    return _run_out(store.get_run(run_id))


@api.get("/runs")
def runs(p: int = PageQ, size: int = SizeQ):
    rows, total = store.list_runs(limit=size, offset=(p - 1) * size)
    return {"items": [_run_out(r) for r in rows], "total": total, "page": p, "page_size": size,
            "pages": max(1, math.ceil(total / size))}


@api.get("/runs/active")
def run_active():
    r = store.active_run()
    return _run_out(r) if r else None


@api.get("/runs/{run_id}")
def run_detail(run_id: int):
    r = store.get_run(run_id)
    if r is None:
        raise HTTPException(404, "Ese procesamiento no existe.")
    return _run_out(r)


# ---------------------------------------------------------------- catálogo
def _status_by_product() -> dict[str, dict]:
    run = store.latest_run()
    if run is None or run.package_id != getattr(store.active_package(), "id", None):
        return {}
    return {r["product_id"]: r for r in store.records(run.id)}


@api.get("/catalog/products")
def catalog_products(p: int = PageQ, size: int = SizeQ, q: str | None = None, supplier: str | None = None,
                     status: str | None = None):
    _, pkg = active()
    processed = _status_by_product()
    items = []
    for prod in pkg.products:
        b = prod.base
        rec = processed.get(b.product_id)
        kinds = {f.source_type for f in prod.fragments}
        item = {
            "product_id": b.product_id, "supplier": b.supplier, "sku": b.sku, "brand": b.brand, "model": b.model,
            "supplier_title": b.supplier_title, "supplier_category": b.supplier_category,
            "has_datasheet": "ficha_pdf" in kinds, "has_clarification": "correo" in kinds,
            "status": rec["status"] if rec else None,
            "category_path": rec["category_path"] if rec else None,
        }
        if supplier and b.supplier != supplier:
            continue
        if status and (item["status"] or "SIN_PROCESAR") != status:
            continue
        if not _matches(q, b.product_id, b.sku, b.brand, b.model, b.supplier_title):
            continue
        items.append(item)
    return page(items, p, size, suppliers=sorted({x.base.supplier for x in pkg.products}))


@api.get("/catalog/products/{product_id}")
def catalog_product(product_id: str):
    _, pkg = active()
    try:
        prod = pkg.get(product_id)
    except StopIteration:
        raise HTTPException(404, f"{product_id} no está en el paquete")
    return {"base": prod.base.model_dump(), "fragments": [f.model_dump() for f in prod.fragments],
            "processed": product_id in _status_by_product()}


@api.get("/taxonomy")
def taxonomy():
    _, pkg = active()
    return [template_for(c).model_dump() for c in pkg.taxonomy.values()]


# ---------------------------------------------------------------- taxonomía (administración)
def _category_out(c, attrs: dict) -> dict:
    return {"category_id": c.category_id, "levels": c.levels, "path": " › ".join(c.levels), "leaf": c.levels[-1],
            "required": c.required, "optional": c.optional, "strong": c.strong, "weak": c.weak,
            "supplier_aliases": c.supplier_aliases, "title_type": c.title_type,
            "title_differentiator": c.title_differentiator, "active": c.active,
            "updated_by": c.updated_by, "updated_at": c.updated_at,
            "attribute_labels": {n: attrs[n]["label"] for n in c.required + c.optional if n in attrs}}


def _attribute_out(a, used: dict[str, list[str]]) -> dict:
    return {"name": a.name, "label": a.label, "type": a.type, "unit": a.unit, "aliases": a.aliases,
            "keywords": a.keywords, "used_in": used.get(a.name, []), "updated_by": a.updated_by}


@api.get("/taxonomy/manage")
def taxonomy_manage():
    cats, attrs = store.list_categories(), store.list_attributes()
    adict = {a.name: {"label": a.label} for a in attrs}
    used: dict[str, list[str]] = {}
    for c in cats:
        for n in c.required + c.optional:
            used.setdefault(n, []).append(c.levels[-1])
    counts: dict[str, int] = {}
    try:
        for r in store.records(_current_run_id()):
            counts[r["category_id"]] = counts.get(r["category_id"], 0) + 1
    except HTTPException:
        pass
    return {"categories": [{**_category_out(c, adict), "products": counts.get(c.category_id, 0)} for c in cats],
            "attributes": [_attribute_out(a, used) for a in attrs], "types": list(store.ATTR_TYPES)}


def _taxonomy_changed():
    store.apply_taxonomy()
    _load.cache_clear()


class CategoryIn(BaseModel):
    levels: list[str]
    required: list[str]
    optional: list[str] = []
    strong: list[str] = []
    weak: list[str] = []
    supplier_aliases: list[str] = []
    title_type: str = ""
    title_differentiator: list[str] = []


def _save_category(category_id, body: CategoryIn, user):
    try:
        row = store.save_category(category_id, body.model_dump(), user.name)
    except KeyError:
        raise HTTPException(404, "Categoría no encontrada")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    _taxonomy_changed()
    return _category_out(row, {a.name: {"label": a.label} for a in store.list_attributes()})


@api.post("/taxonomy/categories", status_code=201)
def create_category(body: CategoryIn, user: User = Depends(auth.require_admin)):
    return _save_category(None, body, user)


@api.put("/taxonomy/categories/{category_id}")
def update_category(category_id: str, body: CategoryIn, user: User = Depends(auth.require_admin)):
    return _save_category(category_id, body, user)


class ActiveIn(BaseModel):
    active: bool


@api.patch("/taxonomy/categories/{category_id}")
def toggle_category(category_id: str, body: ActiveIn, user: User = Depends(auth.require_admin)):
    try:
        row = store.set_category_active(category_id, body.active, user.name)
    except KeyError:
        raise HTTPException(404, "Categoría no encontrada")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    _taxonomy_changed()
    return _category_out(row, {a.name: {"label": a.label} for a in store.list_attributes()})


class AttributeIn(BaseModel):
    label: str
    type: str
    unit: str = ""
    aliases: list[str] = []
    keywords: list[str] = []


def _save_attribute(name, body: AttributeIn, user):
    try:
        row = store.save_attribute(name, body.model_dump(), user.name)
    except KeyError:
        raise HTTPException(404, "Atributo no encontrado")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    _taxonomy_changed()
    return _attribute_out(row, {})


@api.post("/taxonomy/attributes", status_code=201)
def create_attribute(body: AttributeIn, user: User = Depends(auth.require_admin)):
    return _save_attribute(None, body, user)


@api.put("/taxonomy/attributes/{name}")
def update_attribute(name: str, body: AttributeIn, user: User = Depends(auth.require_admin)):
    return _save_attribute(name, body, user)


# ---------------------------------------------------------------- plantilla para proveedores
@api.get("/supplier-template")
def supplier_template(_: User = Depends(auth.current_user)):
    """Excel que Arcadia entrega al proveedor: columnas que Altara reconoce y, por categoría, qué debe traer la ficha."""
    from altara.ingest import supplier_template as tpl
    cats = store.master_taxonomy() or active()[1].taxonomy
    labels = {a.name: a.label for a in store.list_attributes()}
    return Response(tpl.build(cats, labels), headers={"Content-Disposition": 'attachment; filename="Plantilla_alta_productos.xlsx"'},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------- unidades
class UnitIn(BaseModel):
    unit: str = ""
    aliases: list[str] = []


class ConversionIn(BaseModel):
    from_unit: str = ""
    to_unit: str = ""
    factor: float


def _store_call(fn, *args):
    try:
        out = fn(*args)
    except LookupError:
        raise HTTPException(404, "No existe.")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    _taxonomy_changed()
    return out


@api.get("/units")
def units(_: User = Depends(auth.current_user)):
    return store.list_units()


@api.post("/units", status_code=201)
def create_unit(body: UnitIn, user: User = Depends(auth.require_admin)):
    _store_call(store.save_unit, body.unit, body.aliases, user.name, True)
    return store.list_units()


@api.put("/units/{unit}")
def update_unit(unit: str, body: UnitIn, user: User = Depends(auth.require_admin)):
    _store_call(store.save_unit, unit, body.aliases, user.name)
    return store.list_units()


@api.delete("/units/{unit}/pending/{alias}")
def dismiss_alias(unit: str, alias: str, _: User = Depends(auth.require_admin)):
    _store_call(store.dismiss_unit_alias, unit, alias)
    return store.list_units()


@api.post("/conversions", status_code=201)
def create_conversion(body: ConversionIn, user: User = Depends(auth.require_admin)):
    return _store_call(store.save_conversion, None, body.model_dump(), user.name)


@api.put("/conversions/{conv_id}")
def update_conversion(conv_id: int, body: ConversionIn, user: User = Depends(auth.require_admin)):
    """Editar el factor o aprobar una propuesta (queda activa)."""
    return _store_call(store.save_conversion, conv_id, body.model_dump(), user.name)


@api.delete("/conversions/{conv_id}")
def delete_conversion(conv_id: int, _: User = Depends(auth.require_admin)):
    _store_call(store.delete_conversion, conv_id)
    return {"ok": True}


@api.get("/taxonomy/{category_id}")
def taxonomy_detail(category_id: str):
    _, pkg = active()
    cat = pkg.taxonomy.get(category_id)
    if cat is None:
        raise HTTPException(404, f"{category_id} no existe en la taxonomía")
    tpl = template_for(cat)
    return {**tpl.model_dump(), "response_schema": response_schema(tpl)}


# ---------------------------------------------------------------- reglas
def _rule_out(r) -> dict:
    if r.kind != "sistema":
        return _custom_out(r)
    effect, how = application(r.rule_id)
    if r.rule_id in PARAMETERS:   # el texto de aplicación refleja los parámetros vigentes
        how = _apply_params(r.rule_id, how, r.params or {})
    spec = PARAMETERS.get(r.rule_id, {})
    return {
        "rule_id": r.rule_id, "topic": r.topic, "text": r.text, "effect": effect, "application": how,
        "kind": "sistema", "config": {}, "active": r.active, "locked": r.rule_id in LOCKED, "updated_by": r.updated_by, "updated_at": r.updated_at,
        "params": [{"key": k, "label": lab, "unit": unit, "min": lo, "max": hi, "value": (r.params or {}).get(k)}
                   for k, (lab, unit, lo, hi) in spec.items()],
    }


def _apply_params(rule_id: str, text: str, params: dict) -> str:
    rules = config.load()["rules"]
    if rule_id == "R02":
        return text.replace(f"{rules['title_max_chars']} caracteres", f"{params.get('title_max_chars'):g} caracteres")
    if rule_id == "R08":
        v = rules["market_voltage"]
        return text.replace(f"{v['min']} y {v['max']} V", f"{params.get('v_min'):g} y {params.get('v_max'):g} V")
    return text


def _catalog() -> dict:
    """Atributos y categorías de la taxonomía activa, para construir reglas."""
    _, pkg = active()
    attrs: dict[str, dict] = {}
    for cid, cat in pkg.taxonomy.items():
        for a in template_for(cat).attributes:
            d = attrs.setdefault(a.name, {"name": a.name, "label": a.label, "type": a.type, "unit": a.unit,
                                          "categories": []})
            d["categories"].append(cid)
    return {
        "kinds": custom_rules.KINDS, "fields": custom_rules.FIELDS,
        "attributes": sorted(attrs.values(), key=lambda a: a["label"]),
        "categories": [{"category_id": cid, "path": c.path.replace(">", "›"), "leaf": c.leaf}
                       for cid, c in pkg.taxonomy.items()],
        "suppliers": [x.name for x in store.list_suppliers()],
    }


def _custom_out(r) -> dict:
    cat = _catalog()
    labels = {a["name"]: a["label"] for a in cat["attributes"]}
    leaves = {c["category_id"]: c["leaf"] for c in cat["categories"]}
    try:
        how = custom_rules.describe(r.kind, r.config or {}, labels, leaves,
                                    {a["name"]: a["unit"] for a in cat["attributes"]})
    except Exception:
        how = "La configuración de la regla ya no coincide con la taxonomía; edítala."
    return {"rule_id": r.rule_id, "topic": r.topic, "text": r.text, "kind": r.kind, "kind_label": custom_rules.KINDS.get(r.kind),
            "config": r.config or {}, "effect": r.effect or "bloquea", "application": how, "active": r.active,
            "locked": False, "updated_by": r.updated_by, "updated_at": r.updated_at, "params": []}


@api.get("/rules")
def rules():
    return [_rule_out(r) for r in store.list_rules()]


@api.get("/rules/catalog")
def rules_catalog():
    return _catalog()


class CustomRuleIn(BaseModel):
    kind: str
    topic: str = ""
    text: str = ""
    effect: str = "bloquea"
    config: dict = {}


def _validated(body: CustomRuleIn) -> dict:
    cat = _catalog()
    try:
        return custom_rules.validate(body.kind, body.config, body.effect,
                                     {a["name"]: a for a in cat["attributes"]},
                                     {c["category_id"] for c in cat["categories"]})
    except custom_rules.RuleConfigError as e:
        raise HTTPException(400, str(e))


@api.post("/rules", status_code=201)
def create_rule(body: CustomRuleIn, user: User = Depends(auth.require_admin)):
    cfg = _validated(body)
    try:
        r = store.create_rule(body.kind, body.topic, body.text, cfg, body.effect, user.name)
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    return _rule_out(r)


@api.put("/rules/{rule_id}")
def replace_rule(rule_id: str, body: CustomRuleIn, user: User = Depends(auth.require_admin)):
    cfg = _validated(body)
    try:
        r = store.update_custom_rule(rule_id, user.name, body.topic, body.text, cfg, body.effect)
    except KeyError:
        raise HTTPException(404, f"{rule_id} no existe")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    return _rule_out(r)


@api.delete("/rules/{rule_id}")
def delete_rule(rule_id: str, user: User = Depends(auth.require_admin)):
    try:
        store.delete_rule(rule_id, user.name)
    except KeyError:
        raise HTTPException(404, f"{rule_id} no existe")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


PREVIEW_IA_LIMIT = 6


@api.post("/rules/preview")
def preview_rule(body: CustomRuleIn):
    """Qué productos del último procesamiento incumplirían la regla, sin guardarla."""
    cfg = _validated(body)
    rule = custom_rules.CustomRule("NUEVA", body.topic or "Regla nueva", body.kind, cfg, body.effect)
    try:
        run_id = _current_run_id()
    except HTTPException:
        return {"evaluated": 0, "in_scope": 0, "hits": [], "note": "Procesa un paquete para probar la regla."}
    _, pkg = active()
    free_text = {p.base.product_id: p.base.free_text for p in pkg.products}
    judge, usage, note = None, [], None
    if rule.kind == "ia":
        llm = LLMClient()
        if not llm.enabled:
            return {"evaluated": 0, "in_scope": 0, "hits": [],
                    "note": "La IA no está configurada: esta regla se evaluará al procesar con IA."}
        from altara.pipeline import make_judge
        judge = make_judge(llm, usage)
    hits, evaluated, in_scope = [], 0, 0
    from altara.models import AttributeValue
    from altara import content as content_mod
    for rec in sorted(store.records(run_id), key=lambda r: r["product_id"]):
        cat = pkg.taxonomy.get(rec["category_id"])
        if cat is None or not rule.applies_to(rec["category_id"], rec["supplier"]):
            continue
        in_scope += 1
        if judge and evaluated >= PREVIEW_IA_LIMIT:
            continue
        evaluated += 1
        attrs = {}
        for a in rec["attributes"]:
            av = AttributeValue.model_validate(a)
            attrs[av.name] = custom_rules.Attr(av.value, av.unit, content_mod.display(av))
        ctx = custom_rules.Context(
            product_id=rec["product_id"], category_id=rec["category_id"], supplier=rec["supplier"],
            title=rec["suggested_title"], description=rec["description"],
            supplier_text=f"{rec['supplier_title']}. {free_text.get(rec['product_id'], '')}",
            attrs=attrs, labels={a.name: a.label for a in template_for(cat).attributes})
        for msg in custom_rules.evaluate(rule, ctx, judge):
            hits.append({"product_id": rec["product_id"], "title": rec["suggested_title"],
                         "status": rec["status"], "message": msg})
    if judge and in_scope > evaluated:
        note = f"Con IA se prueba en {evaluated} de {in_scope} productos para no generar costo; al procesar se evalúan todos."
    cost = round(sum(max(u.cost_usd, 0) for u in usage), 6)
    newly = len({h["product_id"] for h in hits if h["status"] == "APROBADO"})
    return {"evaluated": evaluated, "in_scope": in_scope, "hits": hits, "note": note, "cost_usd": cost,
            "newly_blocked": newly if rule.effect == "bloquea" else 0}


class RuleIn(BaseModel):
    text: str | None = None
    active: bool | None = None
    params: dict[str, float] | None = None


@api.patch("/rules/{rule_id}")
def update_rule(rule_id: str, body: RuleIn, user: User = Depends(auth.require_admin)):
    try:
        r = store.update_rule(rule_id, user.name, text=body.text, active=body.active, params=body.params)
    except KeyError:
        raise HTTPException(404, f"{rule_id} no existe")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    return _rule_out(r)


@api.get("/rules/{rule_id}/history")
def rule_history(rule_id: str):
    return [{"user": c.user, "ts": c.ts, "change": c.change} for c in store.rule_history(rule_id)]


# ---------------------------------------------------------------- registros (bandeja)
def _current_run_id() -> int:
    run = store.latest_run()
    if run is None:
        raise HTTPException(404, "Aún no hay productos procesados.")
    return run.id


def _has_reason(r: dict, reason: str) -> bool:
    if reason == "corregido":
        return any(a["status"] == "corregido_por_aclaracion" for a in r["attributes"])
    if reason == "convertido":
        return any(a["status"] == "convertido" for a in r["attributes"])
    if reason == "reclasificado":
        return r["category_changed"]
    return any(x["code"] == reason for x in r["reasons"])


SORTS = {
    "prioridad": lambda r: (r["status"] != "REVISION_HUMANA", r["confidence"], r["product_id"]),
    "confianza": lambda r: (r["confidence"], r["product_id"]),
    "-confianza": lambda r: (-r["confidence"], r["product_id"]),
    "producto": lambda r: r["product_id"],
}


@api.get("/records")
def list_records(p: int = PageQ, size: int = SizeQ, q: str | None = None, status: str | None = None,
                 category: str | None = None, supplier: str | None = None, decision: str | None = None,
                 reason: str | None = None, sort: str = "prioridad"):
    run_id = _current_run_id()
    all_records = store.records(run_id)
    out = []
    for r in all_records:
        if status and r["status"] != status:
            continue
        if category and r["category_id"] != category:
            continue
        if supplier and r["supplier"] != supplier:
            continue
        if decision == "pendiente" and (r["status"] != "REVISION_HUMANA" or r.get("human_decision")):
            continue
        if decision == "decidido" and not r.get("human_decision"):
            continue
        if reason and not _has_reason(r, reason):
            continue
        if not _matches(q, r["product_id"], r["sku"], r["suggested_title"], r["supplier_title"], r["brand"]):
            continue
        out.append(r)
    out.sort(key=SORTS.get(sort, SORTS["prioridad"]))
    facets = {
        "status": {s: sum(r["status"] == s for r in all_records) for s in ("APROBADO", "REVISION_HUMANA")},
        "pending": sum(r["status"] == "REVISION_HUMANA" and not r.get("human_decision") for r in all_records),
        "decided": sum(bool(r.get("human_decision")) for r in all_records),
        "categories": sorted({(r["category_id"], r["category_path"]) for r in all_records}),
        "suppliers": sorted({r["supplier"] for r in all_records}),
    }
    return page(out, p, size, run_id=run_id, facets=facets)


@api.get("/records/{product_id}")
def get_record(product_id: str):
    run_id = _current_run_id()
    rec = store.record(run_id, product_id)
    if rec is None:
        raise HTTPException(404, f"{product_id} no existe en el último procesamiento")
    queue = [r["product_id"] for r in sorted(store.records(run_id), key=SORTS["prioridad"])
             if r["status"] == "REVISION_HUMANA"]
    i = queue.index(product_id) if product_id in queue else -1
    srow = next((x for x in store.list_suppliers() if x.name == rec["supplier"]), None)
    mapped = next((m for m in store.category_maps(rec["supplier"])
                   if m.supplier_category_key == fold(rec.get("supplier_category", ""))), None)
    rec["supplier_info"] = {"id": srow.id if srow else None,
                            "category_map": mapped.category_id if mapped else None}
    rec["queue"] = {"position": i + 1, "total": len(queue),
                    "prev": queue[i - 1] if i > 0 else None,
                    "next": queue[i + 1] if 0 <= i < len(queue) - 1 else None}
    return rec


FILL_SOURCES = {"correo": "Correo del proveedor", "llamada": "Llamada con el proveedor",
                "fabricante": "Sitio o manual del fabricante", "producto": "Producto físico o empaque", "otro": "Otra fuente"}


class FilledIn(BaseModel):
    value: str
    source: str
    note: str = ""


class DecisionIn(BaseModel):
    decision: str
    comment: str = ""
    chosen_values: dict[str, str] = {}
    filled_values: dict[str, FilledIn] = {}


@api.post("/records/{product_id}/decision")
def post_decision(product_id: str, body: DecisionIn, user: User = Depends(auth.current_user)):
    if body.decision not in ("aprobar", "rechazar", "editar"):
        raise HTTPException(400, "Decisión no válida.")
    run_id = _current_run_id()
    rec = store.record(run_id, product_id)
    if rec is None:
        raise HTTPException(404, f"{product_id} no existe")
    filled = {}
    for name, f in body.filled_values.items():
        if name not in rec.get("missing_required", []):
            raise HTTPException(400, f"{name} no es un dato faltante de este producto.")
        if not f.value.strip():
            continue
        if f.source not in FILL_SOURCES:
            raise HTTPException(400, "Indica de dónde sale el dato.")
        if f.source == "otro" and not f.note.strip():
            raise HTTPException(400, "Con «Otra fuente», explica de dónde sale el dato.")
        filled[name] = {"value": f.value.strip(), "source": f.source, "source_label": FILL_SOURCES[f.source],
                        "note": f.note.strip()}
    d = HumanDecision(decision=body.decision, user=user.name, comment=body.comment,
                      chosen_values=body.chosen_values, filled_values=filled,
                      ts=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    store.save_decision(run_id, product_id, d, user_id=user.id)
    return get_record(product_id)


# ---------------------------------------------------------------- proveedores
def _supplier_row(row, score, settings: dict) -> dict:
    out = {"id": row.id, "name": row.name, "policy": row.policy, "policy_label": store.POLICIES[row.policy],
           "notes": row.notes, "updated_by": row.updated_by}
    stats = sup.score_out(score, settings) if score else {"products": 0, "index": None, "level": None,
                                                         "main_issues": [], "approval_rate": 0, "avg_confidence": 0}
    out.update(stats)
    out["supervision"] = sup.supervision_reason(row.policy, score, settings)
    return out


def _all_suppliers() -> list[dict]:
    if not store.list_suppliers():   # primera vez: registra los del paquete de ejemplo
        try:
            if row := store.active_package():
                _refresh_summary(row)
        except Exception:
            pass
    settings = store.supplier_settings()
    scores = store.supplier_scores()
    store.sync_suppliers(scores)
    maps = store.category_maps()
    rows = []
    for row in store.list_suppliers():
        r = _supplier_row(row, scores.get(row.name), settings)
        r["category_maps"] = sum(m.supplier == row.name for m in maps)
        rows.append(r)
    return rows


LEVEL_ORDER = {"C": 0, "B": 1, "A": 2, None: 3}


@api.get("/suppliers")
def list_suppliers(p: int = PageQ, size: int = SizeQ, q: str | None = None, level: str | None = None,
                   sort: str = "nivel"):
    rows = _all_suppliers()
    facets = {"A": 0, "B": 0, "C": 0, "sin_nivel": 0}
    for r in rows:
        facets[r["level"] or "sin_nivel"] += 1
    out = [r for r in rows if _matches(q, r["name"])
           and (not level or (r["level"] or "sin_nivel") == level)]
    keys = {"nivel": lambda r: (LEVEL_ORDER[r["level"]], r["index"] if r["index"] is not None else 999, r["name"]),
            "nombre": lambda r: r["name"].lower(),
            "productos": lambda r: -r["products"]}
    out.sort(key=keys.get(sort, keys["nivel"]))
    return page(out, p, size, facets=facets, settings=store.supplier_settings())


@api.get("/suppliers/settings")
def supplier_settings():
    return store.supplier_settings()


class SupplierSettingsIn(BaseModel):
    level_a: int | None = None
    level_b: int | None = None
    min_products: int | None = None
    review_level_c: bool | None = None


@api.put("/suppliers/settings")
def update_supplier_settings(body: SupplierSettingsIn, user: User = Depends(auth.require_admin)):
    try:
        return store.update_supplier_settings(body.model_dump(exclude_none=True), user.name)
    except store.RuleError as e:
        raise HTTPException(400, str(e))


def _taxonomy_names() -> dict[str, str]:
    try:
        _, pkg = active()
        return {cid: c.path.replace(">", "›") for cid, c in pkg.taxonomy.items()}
    except Exception:
        return {}


def _map_out(m, names: dict[str, str]) -> dict:
    return {"id": m.id, "supplier": m.supplier, "supplier_category": m.supplier_category,
            "category_id": m.category_id, "category": names.get(m.category_id, m.category_id),
            "source": m.source, "created_by": m.created_by, "created_at": m.created_at}


@api.get("/suppliers/{supplier_id}")
def supplier_detail(supplier_id: int):
    row = store.get_supplier(supplier_id)
    if row is None:
        raise HTTPException(404, "Proveedor no encontrado")
    settings = store.supplier_settings()
    score = store.supplier_scores(row.name).get(row.name)
    names = _taxonomy_names()
    out = _supplier_row(row, score, settings)
    out["issues_detail"] = [{"key": k, "label": label, "count": (score.issues[k] if score else 0)}
                            for k, label in sup.ISSUES]
    out["history"] = store.supplier_history(row.name)
    out["category_maps"] = [_map_out(m, names) for m in store.category_maps(row.name)]
    confirmed = {m["supplier_category"].lower() for m in out["category_maps"]}
    # categorías que el proveedor usó y aún no tienen equivalencia confirmada
    # general: ya la reconoce la taxonomía; si no, es una sugerida (hoy cuenta como reclasificación)
    out["unmapped"] = [{"supplier_category": sc, "category_id": cid, "category": names.get(cid, cid),
                        "general": not changed}
                       for sc, (cid, changed) in sorted((score.supplier_categories if score else {}).items(),
                                                        key=lambda kv: (not kv[1][1], kv[0]))
                       if sc.lower() not in confirmed]
    out["settings"] = settings
    out["policies"] = store.POLICIES
    return out


class SupplierIn(BaseModel):
    policy: str | None = None
    notes: str | None = None


@api.patch("/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, body: SupplierIn, user: User = Depends(auth.require_admin)):
    try:
        store.update_supplier(supplier_id, user.name, policy=body.policy, notes=body.notes)
    except KeyError:
        raise HTTPException(404, "Proveedor no encontrado")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    return supplier_detail(supplier_id)


class CategoryMapIn(BaseModel):
    supplier: str
    supplier_category: str
    category_id: str


@api.post("/supplier-categories")
def save_category_map(body: CategoryMapIn, user: User = Depends(auth.current_user)):
    """La puede confirmar un revisor desde el detalle del producto o un administrador en «Proveedores»."""
    if body.category_id not in _taxonomy_names():
        raise HTTPException(400, "La categoría no existe en la taxonomía.")
    if body.supplier not in {s.name for s in store.list_suppliers()}:
        raise HTTPException(404, "Proveedor no encontrado")
    try:
        m = store.save_category_map(body.supplier, body.supplier_category, body.category_id, user.name,
                                    source="manual" if user.role == "admin" else "revisor")
    except store.RuleError as e:
        raise HTTPException(400, str(e))
    return _map_out(m, _taxonomy_names())


@api.delete("/supplier-categories/{map_id}")
def delete_category_map(map_id: int, _: User = Depends(auth.require_admin)):
    try:
        store.delete_category_map(map_id)
    except KeyError:
        raise HTTPException(404, "Equivalencia no encontrada")
    return {"ok": True}


@api.get("/metrics")
def metrics():
    run = store.latest_run()
    if run is None:
        return {"run": None, "summary": {}}
    pkg = store.get_package(run.package_id) if run.package_id else None
    return {"run": _run_out(run), "summary": run.summary,
            "package": _package_out(pkg, with_files=False) if pkg else None}


app.include_router(public)
app.include_router(api)
