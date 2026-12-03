"""Operaciones de lectura y escritura que usan la API y el pipeline."""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from altara import config
from altara import suppliers as sup
from altara.db.schema import (AppSetting, AttributeRow, CategoryRow, ColumnMapping, Decision, Package, Record, RuleChange, RuleSetting, Run, Supplier,
                              SupplierCategoryMap, UnitConversion, UnitRow, session)
from altara.models import HumanDecision, ProductRecord, PublicationRule
from altara.normalize import fold
from altara.rules import custom as custom_rules
from altara.rules.settings import LOCKED, PARAMETERS, RuleSet, default_params


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- paquetes
def ensure_sample_package() -> Package:
    """Registra el paquete de ejemplo (data/input) la primera vez."""
    with session() as s:
        pkg = s.scalars(select(Package).where(Package.origin == "ejemplo")).first()
        if pkg:
            return pkg
        pkg = Package(name="Paquete Arcadia · septiembre 2025", path=str(config.path("input")), origin="ejemplo",
                      uploaded_by="Altara")
        s.add(pkg)
        s.commit()
        return pkg


def create_package(name: str, path: Path, uploaded_by: str, files: list[dict], products: int,
                   suppliers: list[str], warnings: list[str]) -> Package:
    sync_suppliers(suppliers)
    with session() as s:
        pkg = Package(name=name, path=str(path), uploaded_by=uploaded_by, files=files, products=products,
                      suppliers=suppliers, warnings=warnings)
        s.add(pkg)
        s.commit()
        return pkg


def update_package_summary(package_id: int, products: int, suppliers: list[str], warnings: list[str],
                           files: list[dict]) -> None:
    sync_suppliers(suppliers)
    with session() as s:
        pkg = s.get(Package, package_id)
        pkg.products, pkg.suppliers, pkg.warnings, pkg.files = products, suppliers, warnings, files
        s.commit()


def add_package_event(package_id: int, event: dict) -> None:
    with session() as s:
        pkg = s.get(Package, package_id)
        pkg.history = [*(pkg.history or []), event]
        s.commit()


def last_done_run(package_id: int) -> Run | None:
    with session() as s:
        return s.scalars(select(Run).where(Run.package_id == package_id, Run.state == "done")
                         .order_by(Run.id.desc()).limit(1)).first()


def carry_decisions(from_run: int, to_run: int, exclude: set[str]) -> int:
    """Al reprocesar porque llegaron documentos nuevos, los productos que no cambiaron conservan su bitácora
    (decisiones, valores elegidos y datos completados). Los afectados vuelven a revisarse."""
    with session() as s:
        rows = list(s.scalars(select(Decision).where(Decision.run_id == from_run).order_by(Decision.id)))
        n = 0
        for d in rows:
            if d.product_id in exclude:
                continue
            s.add(Decision(run_id=to_run, product_id=d.product_id, decision=d.decision, user=d.user,
                           user_id=d.user_id, comment=d.comment, chosen_values=d.chosen_values,
                           filled_values=d.filled_values, ts=d.ts))
            n += 1
        s.commit()
        return n


def get_package(package_id: int) -> Package | None:
    with session() as s:
        return s.get(Package, package_id)


def list_packages() -> list[Package]:
    with session() as s:
        return list(s.scalars(select(Package).order_by(Package.id.desc())))


def sample_enabled() -> bool:
    """ALTARA_SAMPLE_PACKAGE=0 (producción): no se registra el paquete de ejemplo; data/input solo siembra
    la taxonomía y las reglas, y los paquetes se cargan desde la interfaz."""
    return os.environ.get("ALTARA_SAMPLE_PACKAGE", "1") != "0"


def active_package() -> Package | None:
    """El del último procesamiento terminado; si no hay, el último cargado."""
    run = latest_run()
    if run and run.package_id:
        pkg = get_package(run.package_id)
        if pkg:
            return pkg
    with session() as s:
        pkg = s.scalars(select(Package).order_by(Package.id.desc())).first()
    return pkg or (ensure_sample_package() if sample_enabled() else None)


# --------------------------------------------------------------------------- reglas
def ensure_rules(source: list[PublicationRule]) -> None:
    """Siembra las reglas desde el Excel del paquete si la tabla está vacía."""
    with session() as s:
        if s.scalar(select(func.count()).select_from(RuleSetting)):
            return
        defaults = default_params()
        for r in source:
            s.add(RuleSetting(rule_id=r.rule_id, topic=r.topic, text=r.text, active=True,
                              params=defaults.get(r.rule_id, {})))
        s.commit()


def _rule_num(rule_id: str) -> int:
    digits = "".join(ch for ch in rule_id if ch.isdigit())
    return int(digits) if digits else 0


def list_rules() -> list[RuleSetting]:
    with session() as s:
        rows = list(s.scalars(select(RuleSetting)))
    return sorted(rows, key=lambda r: (_rule_num(r.rule_id), r.rule_id))


def create_rule(kind: str, topic: str, text: str, config_: dict, effect: str, user: str) -> RuleSetting:
    """config_ ya validado por rules.custom.validate."""
    topic, text = topic.strip(), text.strip()
    if not topic:
        raise RuleError("Ponle un nombre a la regla.")
    if not text:
        raise RuleError("Escribe qué exige la regla.")
    with session() as s:
        n = max([_rule_num(r) for r in s.scalars(select(RuleSetting.rule_id))] + [0]) + 1
        row = RuleSetting(rule_id=f"R{n:02d}", topic=topic[:64], text=text, active=True, params={},
                          kind=kind, config=config_, effect=effect, updated_by=user, updated_at=_now())
        s.add(row)
        s.add(RuleChange(rule_id=row.rule_id, user=user, change="Creó la regla."))
        s.commit()
        return row


def update_custom_rule(rule_id: str, user: str, topic: str, text: str, config_: dict, effect: str) -> RuleSetting:
    with session() as s:
        r = s.get(RuleSetting, rule_id)
        if r is None:
            raise KeyError(rule_id)
        if r.kind == "sistema":
            raise RuleError("Las reglas base solo admiten cambios de texto, activación y parámetros.")
        changes = []
        if topic.strip() and topic.strip() != r.topic:
            r.topic = topic.strip()[:64]
            changes.append("Cambió el nombre.")
        if text.strip() and text.strip() != r.text:
            r.text = text.strip()
            changes.append("Actualizó el texto de la regla.")
        if config_ != (r.config or {}):
            r.config = config_
            changes.append("Cambió la configuración del control.")
        if effect != r.effect:
            r.effect = effect
            changes.append("Ahora envía a revisión." if effect == "bloquea" else "Ahora solo informa.")
        if changes:
            r.updated_by, r.updated_at = user, _now()
            s.add(RuleChange(rule_id=rule_id, user=user, change=" ".join(changes)))
        s.commit()
        return r


def delete_rule(rule_id: str, user: str) -> None:
    with session() as s:
        r = s.get(RuleSetting, rule_id)
        if r is None:
            raise KeyError(rule_id)
        if r.kind == "sistema":
            raise RuleError("Las reglas base no se eliminan; puedes desactivarlas.")
        s.delete(r)
        s.add(RuleChange(rule_id=rule_id, user=user, change=f"Eliminó la regla «{r.topic}»."))
        s.commit()


def ruleset() -> RuleSet:
    rs = RuleSet()
    for r in list_rules():
        if r.kind != "sistema":
            if r.active:
                rs.custom.append(custom_rules.CustomRule(r.rule_id, r.topic, r.kind, r.config or {},
                                                         r.effect or "bloquea", r.text))
            continue
        rs.active[r.rule_id] = r.active
        if r.rule_id in PARAMETERS and r.params:
            rs.params[r.rule_id] = {**rs.params.get(r.rule_id, {}), **r.params}
    for m in category_maps():
        rs.supplier_categories.setdefault(fold(m.supplier), {})[m.supplier_category_key] = m.category_id
    settings = supplier_settings()
    scores = supplier_scores()
    for row in list_suppliers():
        if why := sup.supervision_reason(row.policy, scores.get(row.name), settings):
            rs.supervised[fold(row.name)] = why
    return rs


class RuleError(ValueError):
    pass


def update_rule(rule_id: str, user: str, text: str | None = None, active: bool | None = None,
                params: dict | None = None) -> RuleSetting:
    with session() as s:
        r = s.get(RuleSetting, rule_id)
        if r is None:
            raise KeyError(rule_id)
        changes: list[str] = []
        if text is not None and text.strip() and text.strip() != r.text:
            r.text = text.strip()
            changes.append("Actualizó el texto de la regla.")
        if active is not None and active != r.active:
            if rule_id in LOCKED and not active:
                raise RuleError(f"{rule_id} sostiene la trazabilidad y no se puede desactivar.")
            r.active = active
            changes.append("Activó la regla." if active else "Desactivó la regla.")
        if params:
            spec = PARAMETERS.get(rule_id, {})
            new = dict(r.params or {})
            for key, value in params.items():
                if key not in spec:
                    raise RuleError(f"{rule_id} no tiene el parámetro {key}.")
                label, unit, lo, hi = spec[key]
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    raise RuleError(f"{label}: escribe un número.")
                if not lo <= value <= hi:
                    raise RuleError(f"{label}: debe estar entre {lo:g} y {hi:g} {unit}.")
                if new.get(key) != value:
                    changes.append(f"{label}: {new.get(key, '—'):g} → {value:g} {unit}." if isinstance(new.get(key), (int, float))
                                   else f"{label}: {value:g} {unit}.")
                new[key] = int(value) if value == int(value) else value
            if rule_id == "R08" and new.get("v_min", 0) > new.get("v_max", 0):
                raise RuleError("El voltaje mínimo no puede ser mayor que el máximo.")
            r.params = new
        if changes:
            r.updated_by, r.updated_at = user, _now()
            s.add(RuleChange(rule_id=rule_id, user=user, change=" ".join(changes)))
        s.commit()
        return r


def rule_history(rule_id: str, limit: int = 20) -> list[RuleChange]:
    with session() as s:
        return list(s.scalars(select(RuleChange).where(RuleChange.rule_id == rule_id)
                              .order_by(RuleChange.id.desc()).limit(limit)))


# --------------------------------------------------------------------------- corridas
def create_run(mode: str, model: str, package_id: int | None, started_by: str, total: int = 0) -> int:
    with session() as s:
        run = Run(mode=mode, model=model, package_id=package_id, started_by=started_by, total=total, state="queued")
        s.add(run)
        s.commit()
        return run.id


def start_run(mode: str, model: str, package_id: int | None = None, started_by: str = "") -> int:
    rid = create_run(mode, model, package_id, started_by)
    set_progress(rid, 0, 0, "", state="running")
    return rid


def set_progress(run_id: int, done: int, total: int, current: str, state: str | None = None) -> None:
    with session() as s:
        run = s.get(Run, run_id)
        run.done, run.total, run.current = done, total, current
        if state:
            run.state = state
        s.commit()


def finish_run(run_id: int, summary: dict, state: str = "done", error: str = "") -> None:
    with session() as s:
        run = s.get(Run, run_id)
        run.finished_at = _now()
        run.state = state
        run.summary = summary
        run.error = error
        s.commit()


def fail_stale_runs() -> None:
    """Al arrancar: una corrida que quedó «procesando» murió con el proceso anterior."""
    with session() as s:
        for run in s.scalars(select(Run).where(Run.state.in_(("queued", "running")))):
            run.state, run.error, run.finished_at = "failed", "Se interrumpió al reiniciar el servicio.", _now()
        s.commit()


def active_run() -> Run | None:
    with session() as s:
        return s.scalars(select(Run).where(Run.state.in_(("queued", "running"))).order_by(Run.id.desc())).first()


def get_run(run_id: int) -> Run | None:
    with session() as s:
        return s.get(Run, run_id)


def save_records(run_id: int, records: list[ProductRecord]) -> None:
    sync_suppliers(r.supplier for r in records)
    with session() as s:
        for r in records:
            s.add(Record(run_id=run_id, product_id=r.product_id, status=r.status,
                         category_id=r.category_id, supplier=r.supplier, confidence=r.confidence,
                         data=r.model_dump(mode="json")))
        s.commit()


def latest_run() -> Run | None:
    with session() as s:
        return s.scalars(select(Run).where(Run.state == "done").order_by(Run.id.desc()).limit(1)).first()


def list_runs(limit: int = 20, offset: int = 0) -> tuple[list[Run], int]:
    with session() as s:
        total = s.scalar(select(func.count()).select_from(Run))
        rows = list(s.scalars(select(Run).order_by(Run.id.desc()).offset(offset).limit(limit)))
        return rows, total


# --------------------------------------------------------------------------- registros
def _decisions(s, run_id: int) -> dict[str, Decision]:
    out: dict[str, Decision] = {}
    for d in s.scalars(select(Decision).where(Decision.run_id == run_id).order_by(Decision.id)):
        out[d.product_id] = d
    return out


def _decision_out(d: Decision) -> dict:
    return HumanDecision(decision=d.decision, user=d.user, ts=d.ts.isoformat(timespec="seconds"), comment=d.comment,
                         chosen_values=d.chosen_values or {}, filled_values=d.filled_values or {}).model_dump(mode="json")


def _with_decision(rec: Record, d: Decision | None) -> dict:
    data = dict(rec.data)
    if d:
        data["human_decision"] = _decision_out(d)
    return data


def records(run_id: int) -> list[dict]:
    with session() as s:
        decisions = _decisions(s, run_id)
        rows = s.scalars(select(Record).where(Record.run_id == run_id).order_by(Record.product_id))
        return [_with_decision(r, decisions.get(r.product_id)) for r in rows]


def record(run_id: int, product_id: str) -> dict | None:
    with session() as s:
        rec = s.scalars(select(Record).where(Record.run_id == run_id, Record.product_id == product_id)).first()
        if rec is None:
            return None
        history = list(s.scalars(select(Decision).where(Decision.run_id == run_id, Decision.product_id == product_id)
                                 .order_by(Decision.id.desc())))
        data = _with_decision(rec, history[0] if history else None)
        # Bitácora: todas las decisiones, de la más reciente a la más antigua; los datos completados se acumulan.
        data["history"] = [_decision_out(d) for d in history]
        filled: dict[str, dict] = {}
        for d in reversed(history):
            for name, v in (d.filled_values or {}).items():
                filled[name] = {**v, "user": d.user, "ts": d.ts.isoformat(timespec="seconds")}
        data["filled_values"] = filled
        return data


def save_decision(run_id: int, product_id: str, d: HumanDecision, user_id: int | None = None) -> None:
    with session() as s:
        s.add(Decision(run_id=run_id, product_id=product_id, decision=d.decision, user=d.user, user_id=user_id,
                       comment=d.comment, chosen_values=d.chosen_values, filled_values=d.filled_values))
        s.commit()


# --------------------------------------------------------------------------- ajustes
def get_setting(key: str, default: dict) -> dict:
    with session() as s:
        row = s.get(AppSetting, key)
        return {**default, **(row.value if row else {})}


def set_setting(key: str, value: dict, user: str) -> None:
    with session() as s:
        row = s.get(AppSetting, key) or AppSetting(key=key)
        row.value, row.updated_by, row.updated_at = value, user, _now()
        s.add(row)
        s.commit()


# --------------------------------------------------------------------------- proveedores
POLICIES = {"auto": "Según su nivel", "normal": "Flujo normal", "revisar_todo": "Revisar todos sus productos"}


def supplier_settings() -> dict:
    return get_setting("suppliers", sup.DEFAULT_SETTINGS)


def update_supplier_settings(values: dict, user: str) -> dict:
    current = supplier_settings()
    new = dict(current)
    for key in ("level_a", "level_b", "min_products"):
        if key in values:
            try:
                new[key] = int(values[key])
            except (TypeError, ValueError):
                raise RuleError("Escribe números enteros.")
    if "review_level_c" in values:
        new["review_level_c"] = bool(values["review_level_c"])
    if not 0 < new["level_b"] < new["level_a"] <= 100:
        raise RuleError("Los umbrales deben cumplir 0 < nivel B < nivel A ≤ 100.")
    if not 1 <= new["min_products"] <= 1000:
        raise RuleError("El mínimo de productos para calificar debe estar entre 1 y 1000.")
    set_setting("suppliers", new, user)
    return new


def sync_suppliers(names) -> None:
    with session() as s:
        have = set(s.scalars(select(Supplier.name)))
        for n in sorted({n for n in names if n} - have):
            s.add(Supplier(name=n))
        s.commit()


def list_suppliers() -> list[Supplier]:
    with session() as s:
        return list(s.scalars(select(Supplier).order_by(Supplier.name)))


def get_supplier(supplier_id: int) -> Supplier | None:
    with session() as s:
        return s.get(Supplier, supplier_id)


def update_supplier(supplier_id: int, user: str, policy: str | None = None, notes: str | None = None) -> Supplier:
    with session() as s:
        row = s.get(Supplier, supplier_id)
        if row is None:
            raise KeyError(supplier_id)
        if policy is not None:
            if policy not in POLICIES:
                raise RuleError("Política no válida.")
            row.policy = policy
        if notes is not None:
            row.notes = notes.strip()[:2000]
        row.updated_by = user
        s.commit()
        return row


def latest_runs_by_package() -> list[Run]:
    """La última corrida terminada de cada paquete (un paquete reprocesado cuenta una vez)."""
    with session() as s:
        runs = list(s.scalars(select(Run).where(Run.state == "done").order_by(Run.id.desc())))
    seen, out = set(), []
    for r in runs:
        key = r.package_id or f"run{r.id}"
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def _records_with_decisions(run_ids: list[int], supplier: str | None = None) -> list[tuple[dict, str | None, int]]:
    out = []
    with session() as s:
        for run_id in run_ids:
            decisions = _decisions(s, run_id)
            q = select(Record).where(Record.run_id == run_id)
            if supplier:
                q = q.where(Record.supplier == supplier)
            for r in s.scalars(q):
                d = decisions.get(r.product_id)
                out.append((r.data, d.decision if d else None, run_id))
    return out


def supplier_scores(supplier: str | None = None) -> dict[str, sup.SupplierScore]:
    runs = [r.id for r in latest_runs_by_package()]
    return sup.aggregate([(rec, d) for rec, d, _ in _records_with_decisions(runs, supplier)])


def supplier_history(name: str) -> list[dict]:
    """Índice del proveedor en cada corrida terminada (de la más antigua a la más reciente)."""
    with session() as s:
        runs = list(s.scalars(select(Run).where(Run.state == "done").order_by(Run.id)))
    settings = supplier_settings()
    out = []
    for run in runs:
        rows = _records_with_decisions([run.id], name)
        if not rows:
            continue
        score = sup.aggregate([(rec, d) for rec, d, _ in rows])[name]
        pkg = get_package(run.package_id) if run.package_id else None
        out.append({"run_id": run.id, "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                    "package": pkg.name if pkg else "—", "mode": run.mode,
                    **sup.score_out(score, settings)})
    return out


def category_maps(supplier: str | None = None) -> list[SupplierCategoryMap]:
    with session() as s:
        q = select(SupplierCategoryMap).order_by(SupplierCategoryMap.supplier, SupplierCategoryMap.supplier_category)
        if supplier:
            q = q.where(SupplierCategoryMap.supplier == supplier)
        return list(s.scalars(q))


def save_category_map(supplier: str, supplier_category: str, category_id: str, user: str,
                      source: str = "manual") -> SupplierCategoryMap:
    key = fold(supplier_category)
    if not key:
        raise RuleError("Escribe la categoría tal como la nombra el proveedor.")
    with session() as s:
        row = s.scalars(select(SupplierCategoryMap).where(SupplierCategoryMap.supplier == supplier,
                                                          SupplierCategoryMap.supplier_category_key == key)).first()
        row = row or SupplierCategoryMap(supplier=supplier, supplier_category_key=key)
        row.supplier_category, row.category_id = supplier_category.strip(), category_id
        row.source, row.created_by, row.created_at = source, user, _now()
        s.add(row)
        s.commit()
        return row


def delete_category_map(map_id: int) -> None:
    with session() as s:
        row = s.get(SupplierCategoryMap, map_id)
        if row is None:
            raise KeyError(map_id)
        s.delete(row)
        s.commit()


# --------------------------------------------------------------------------- formatos de Excel
def column_mappings() -> dict[str, dict]:
    with session() as s:
        return {m.signature: {"sheet": m.sheet, "mapping": m.mapping} for m in s.scalars(select(ColumnMapping))}


def list_column_mappings() -> list[ColumnMapping]:
    with session() as s:
        return list(s.scalars(select(ColumnMapping).order_by(ColumnMapping.id.desc())))


def save_column_mapping(signature: str, sheet: str, mapping: dict, headers: list[str], user: str) -> None:
    with session() as s:
        row = s.scalars(select(ColumnMapping).where(ColumnMapping.signature == signature)).first() \
            or ColumnMapping(signature=signature)
        row.sheet, row.mapping, row.headers, row.created_by, row.created_at = sheet, mapping, headers, user, _now()
        s.add(row)
        s.commit()


def delete_column_mapping(mapping_id: int) -> None:
    with session() as s:
        row = s.get(ColumnMapping, mapping_id)
        if row is None:
            raise KeyError(mapping_id)
        s.delete(row)
        s.commit()


# --------------------------------------------------------------------------- taxonomía maestra
ATTR_TYPES = ("número", "entero", "sí/no", "texto")


def ensure_taxonomy() -> None:
    """Siembra la taxonomía maestra desde el Excel de referencia y config.yaml (una sola vez)."""
    from altara.ingest import excel_reader
    from altara.templates import describe
    with session() as s:
        if s.scalar(select(func.count()).select_from(CategoryRow)):
            return
    xlsx = config.input_file("excel", config.path("input"))
    if not xlsx.exists():
        return
    cats = excel_reader.read_taxonomy(xlsx)
    cfg = config.base()
    words, rules, ex = cfg.get("classification", {}), cfg.get("rules", {}), cfg.get("extraction", {})
    previous = config._overlay
    config.set_overlay(None)              # describir con config.yaml puro
    try:
        with session() as s:
            names: dict[str, None] = {}
            for cid, c in cats.items():
                w = words.get(cid, {})
                s.add(CategoryRow(category_id=cid, levels=c.path.split(" > "), required=c.required, optional=c.optional,
                                  strong=w.get("strong", []), weak=w.get("weak", []), supplier_aliases=w.get("supplier", []),
                                  title_type=rules.get("title_type", {}).get(cid, c.leaf),
                                  title_differentiator=rules.get("title_differentiator", {}).get(cid, [])))
                names.update(dict.fromkeys(c.required + c.optional))
            for n in names:
                spec = describe(n, False)
                s.add(AttributeRow(name=n, label=spec.label, type=spec.type, unit=spec.unit or "",
                                   aliases=ex.get("label_aliases", {}).get(n, []),
                                   keywords=ex.get("text_keywords", {}).get(n, [])))
            s.commit()
    finally:
        config.set_overlay(previous)


def list_categories(include_inactive: bool = True) -> list[CategoryRow]:
    with session() as s:
        q = select(CategoryRow).order_by(CategoryRow.category_id)
        if not include_inactive:
            q = q.where(CategoryRow.active.is_(True))
        return list(s.scalars(q))


def list_attributes() -> list[AttributeRow]:
    with session() as s:
        return list(s.scalars(select(AttributeRow).order_by(AttributeRow.label)))


def master_taxonomy():
    """Taxonomía administrada en Altara (solo categorías activas); None si aún no se sembró."""
    from altara.models import Category
    rows = list_categories(include_inactive=False)
    if not rows:
        return None
    return {r.category_id: Category(category_id=r.category_id, path=" > ".join(r.levels), leaf=r.levels[-1],
                                    required=list(r.required), optional=list(r.optional)) for r in rows}


def taxonomy_overlay() -> dict:
    cats, attrs = list_categories(), list_attributes()
    if not cats:
        return {}
    return {
        "classification": {c.category_id: {"strong": c.strong, "weak": c.weak, "supplier": c.supplier_aliases}
                           for c in cats},
        "rules": {"title_type": {c.category_id: c.title_type for c in cats if c.title_type},
                  "title_differentiator": {c.category_id: c.title_differentiator for c in cats}},
        "templates": {"attributes": {a.name: {"label": a.label, "type": a.type, "unit": a.unit} for a in attrs}},
        "extraction": {"label_aliases": {a.name: a.aliases for a in attrs},
                       "text_keywords": {a.name: a.keywords for a in attrs}},
    }


def apply_taxonomy() -> None:
    """Taxonomía y unidades administradas → superposición de config.yaml."""
    overlay = config._merge(taxonomy_overlay(), units_overlay())
    config.set_overlay(overlay or None)


def _words(v) -> list[str]:
    seen, out = set(), []
    for w in v or []:
        w = str(w).strip()
        if w and fold(w) not in seen:
            seen.add(fold(w))
            out.append(w)
    return out


def save_category(category_id: str | None, data: dict, user: str) -> CategoryRow:
    """Crea (category_id None) o actualiza una categoría. Valida contra el catálogo de atributos."""
    attrs = {a.name for a in list_attributes()}
    levels = [str(x).strip() for x in data.get("levels") or [] if str(x).strip()]
    required, optional = _words(data.get("required")), _words(data.get("optional"))
    if not levels:
        raise RuleError("Indica al menos el nombre de la categoría.")
    if not required:
        raise RuleError("Una categoría necesita al menos un atributo obligatorio.")
    unknown = [a for a in required + optional if a not in attrs]
    if unknown:
        raise RuleError(f"Atributos que no existen: {', '.join(unknown)}.")
    if set(required) & set(optional):
        raise RuleError("Un atributo no puede ser obligatorio y opcional a la vez.")
    diff = [a for a in _words(data.get("title_differentiator")) if a in required + optional]
    strong = _words(data.get("strong"))
    if not strong:
        raise RuleError("Agrega al menos una palabra que identifique la categoría (p. ej. «licuadora»).")
    with session() as s:
        if category_id is None:
            n = max([_rule_num(c) for c in s.scalars(select(CategoryRow.category_id))] + [0]) + 1
            prefix = re.sub(r"[^A-Z]", "", fold(levels[-1]).upper())[:3] or "CAT"
            category_id = f"{prefix}{n:03d}"
            while s.get(CategoryRow, category_id):
                n += 1
                category_id = f"{prefix}{n:03d}"
            row = CategoryRow(category_id=category_id)
            s.add(row)
        else:
            row = s.get(CategoryRow, category_id)
            if row is None:
                raise KeyError(category_id)
        row.levels, row.required, row.optional = levels, required, optional
        row.strong, row.weak = strong, _words(data.get("weak"))
        row.supplier_aliases = _words(data.get("supplier_aliases"))
        row.title_type = (data.get("title_type") or levels[-1]).strip()[:64]
        row.title_differentiator = diff
        row.updated_by, row.updated_at = user, _now()
        s.commit()
        return row


def set_category_active(category_id: str, active: bool, user: str) -> CategoryRow:
    with session() as s:
        row = s.get(CategoryRow, category_id)
        if row is None:
            raise KeyError(category_id)
        if not active and s.scalar(select(func.count()).select_from(CategoryRow)
                                   .where(CategoryRow.active.is_(True))) <= 1:
            raise RuleError("Debe quedar al menos una categoría activa.")
        row.active, row.updated_by, row.updated_at = active, user, _now()
        s.commit()
        return row


def save_attribute(name: str | None, data: dict, user: str) -> AttributeRow:
    label = (data.get("label") or "").strip()
    typ = data.get("type")
    unit = (data.get("unit") or "").strip()[:16]
    if not label:
        raise RuleError("Ponle un nombre visible al atributo.")
    if typ not in ATTR_TYPES:
        raise RuleError("Tipo de atributo no válido.")
    if typ == "número" and not unit:
        raise RuleError("Un atributo numérico necesita unidad (W, L, kg…).")
    with session() as s:
        if name is None:
            base_name = re.sub(r"[^a-z0-9áéíóúñ]+", "_", label.lower()).strip("_")
            if typ == "número" and unit:
                base_name += "_" + re.sub(r"[^a-z0-9]+", "", fold(unit))
            if not base_name:
                raise RuleError("Nombre no válido.")
            if s.get(AttributeRow, base_name):
                raise RuleError(f"Ya existe un atributo «{base_name}».")
            row = AttributeRow(name=base_name)
            s.add(row)
        else:
            row = s.get(AttributeRow, name)
            if row is None:
                raise KeyError(name)
        row.label, row.type, row.unit = label[:80], typ, unit if typ in ("número", "texto") else ""
        row.aliases, row.keywords = _words(data.get("aliases")), _words(data.get("keywords"))
        row.updated_by = user
        s.commit()
        return row


# --------------------------------------------------------------------------- unidades y conversiones
# Unidades frecuentes en fichas importadas que no trae config.yaml. Se reconocen, pero solo se
# convierten las que tienen un factor activo.
EXTRA_UNITS = {
    "lb": ["lb", "lbs", "libra", "libras"], "oz": ["oz", "onza", "onzas"], "gal": ["gal", "galon", "galón", "galones"],
    "mL": ["ml", "mililitro", "mililitros"], "g": ["gr", "gramo", "gramos"], "mm": ["mm", "milímetro", "milímetros"],
    "kW": ["kw", "kilowatt", "kilowatts", "kilovatios"],
}
SEED_CONVERSIONS = [("mL", "L", 0.001), ("g", "kg", 0.001), ("mm", "cm", 0.1), ("kW", "W", 1000), ("pulg", "cm", 2.54)]


def ensure_units() -> None:
    with session() as s:
        if s.scalar(select(func.count()).select_from(UnitRow)):
            return
        syn = {**config.base()["extraction"]["unit_synonyms"], **EXTRA_UNITS}
        for unit, words in syn.items():
            s.add(UnitRow(unit=unit, aliases=[str(w) for w in words], updated_by="sistema"))
        for a, b, f in SEED_CONVERSIONS:
            s.add(UnitConversion(from_unit=a, to_unit=b, factor=f, status="activa", source="sistema",
                                 created_by="sistema", approved_by="sistema"))
        s.commit()


def units_overlay() -> dict:
    with session() as s:
        units = list(s.scalars(select(UnitRow)))
        convs = list(s.scalars(select(UnitConversion).where(UnitConversion.status == "activa")))
    if not units:
        return {}
    return {"extraction": {"unit_synonyms": {u.unit: u.aliases for u in units}},
            "rules": {"unit_conversions": [{"from": c.from_unit, "to": c.to_unit, "factor": c.factor} for c in convs]}}


def _conv_out(c: UnitConversion) -> dict:
    from altara.rules.units import reference_check
    check, ref = reference_check(c.from_unit, c.to_unit, c.factor)
    return {"id": c.id, "from_unit": c.from_unit, "to_unit": c.to_unit, "factor": c.factor, "status": c.status,
            "source": c.source, "alias": c.alias, "rationale": c.rationale, "example": c.example or None,
            "occurrences": c.occurrences, "check": check, "reference": ref, "created_by": c.created_by,
            "created_at": c.created_at.isoformat() if c.created_at else None, "approved_by": c.approved_by}


def list_units() -> dict:
    attrs = list_attributes()
    with session() as s:
        units = list(s.scalars(select(UnitRow).order_by(UnitRow.unit)))
        convs = list(s.scalars(select(UnitConversion).order_by(UnitConversion.from_unit, UnitConversion.to_unit)))
    used = {}
    for a in attrs:
        if a.unit:
            used.setdefault(a.unit, []).append(a.label)
    return {
        "units": [{"unit": u.unit, "aliases": u.aliases, "pending": u.pending or [], "attributes": used.get(u.unit, [])}
                  for u in units],
        "conversions": [_conv_out(c) for c in convs if c.status == "activa"],
        "proposals": [_conv_out(c) for c in convs if c.status == "propuesta"],
        "liters_per_ft3": ruleset().liters_per_ft3,
    }


def _unit_names() -> set[str]:
    with session() as s:
        return set(s.scalars(select(UnitRow.unit)))


def save_unit(unit: str, aliases: list, user: str, new: bool = False) -> None:
    unit = (unit or "").strip()
    if not unit or len(unit) > 16:
        raise RuleError("Indica el símbolo de la unidad (hasta 16 caracteres).")
    words = _words([unit, *aliases])
    taken = {fold(w): u.unit for u in _all_units() if u.unit != unit for w in [u.unit, *u.aliases]}
    clash = [w for w in words if fold(w) in taken]
    if clash:
        raise RuleError(f"«{clash[0]}» ya se usa para {taken[fold(clash[0])]}.")
    with session() as s:
        row = s.get(UnitRow, unit)
        if new and row:
            raise RuleError(f"La unidad {unit} ya existe.")
        if not new and not row:
            raise LookupError(unit)
        row = row or UnitRow(unit=unit, pending=[])
        row.aliases = words[1:] if fold(words[0]) == fold(unit) else words
        row.pending = [p for p in row.pending or [] if fold(p["alias"]) not in {fold(w) for w in row.aliases}]
        row.updated_by = user
        s.add(row)
        s.commit()


def _all_units() -> list[UnitRow]:
    with session() as s:
        return list(s.scalars(select(UnitRow)))


def dismiss_unit_alias(unit: str, alias: str) -> None:
    with session() as s:
        row = s.get(UnitRow, unit)
        if not row:
            raise LookupError(unit)
        row.pending = [p for p in row.pending or [] if p["alias"] != alias]
        s.commit()


def _check_factor(src: str, dst: str, factor) -> float:
    try:
        factor = float(factor)
    except (TypeError, ValueError):
        raise RuleError("El factor debe ser un número.")
    if not factor > 0:
        raise RuleError("El factor debe ser mayor que cero.")
    if src == dst:
        raise RuleError("Origen y destino son la misma unidad.")
    if (src, dst) == ("L", "ft³"):
        raise RuleError("La conversión L → ft³ se ajusta en la regla R07.")
    return factor


def save_conversion(conv_id: int | None, data: dict, user: str) -> dict:
    """Crea o edita una conversión activa. Aprobar una propuesta es editarla con status «activa»."""
    names = _unit_names()
    with session() as s:
        row = s.get(UnitConversion, conv_id) if conv_id else None
        if conv_id and not row:
            raise LookupError(conv_id)
        src = row.from_unit if row else str(data.get("from_unit", "")).strip()
        dst = row.to_unit if row else str(data.get("to_unit", "")).strip()
        if (not row and src not in names) or dst not in names:
            raise RuleError("Elige unidades que existan en la lista.")
        factor = _check_factor(src, dst, data.get("factor", row.factor if row else None))
        if not row:
            if s.scalar(select(UnitConversion).where(UnitConversion.from_unit == src, UnitConversion.to_unit == dst)):
                raise RuleError(f"Ya existe la conversión {src} → {dst}.")
            row = UnitConversion(from_unit=src, to_unit=dst, source="manual", created_by=user)
            s.add(row)
        approving = row.status == "propuesta"
        row.factor, row.status = factor, "activa"
        if approving or row.source == "manual":
            row.approved_by = user
        s.commit()
        out = _conv_out(row)
    if approving and src not in names:          # unidad nueva propuesta por la IA: se crea con su escritura
        save_unit(src, [out["alias"]] if out["alias"] else [], user, new=True)
    elif approving and out["alias"]:
        unit = next(u for u in _all_units() if u.unit == src)
        save_unit(src, [*unit.aliases, out["alias"]], user)
    return out


def delete_conversion(conv_id: int) -> None:
    with session() as s:
        row = s.get(UnitConversion, conv_id)
        if not row:
            raise LookupError(conv_id)
        s.delete(row)
        s.commit()


def record_unit_findings(gaps: list[dict], aliases: dict[str, dict], proposer=None) -> int:
    """Tras un procesamiento: unidades que la IA reconoció (por confirmar como sinónimo) y valores que
    no se pudieron convertir (propuesta de factor, de la IA si está disponible). Devuelve las propuestas nuevas."""
    with session() as s:
        for alias, info in aliases.items():
            row = s.get(UnitRow, info["unit"])
            if row and fold(alias) not in {fold(w) for w in [row.unit, *row.aliases]} and \
                    all(fold(p["alias"]) != fold(alias) for p in row.pending or []):
                row.pending = [*(row.pending or []), {"alias": alias, "example": info.get("example", "")}]
        s.commit()
    created = 0
    seen: set[tuple[str, str]] = set()
    for g in gaps:
        key = (g["unit"], g["target"])
        if key in seen:
            continue
        seen.add(key)
        count = sum(1 for x in gaps if (x["unit"], x["target"]) == key)
        with session() as s:
            row = s.scalar(select(UnitConversion).where(
                ((UnitConversion.from_unit == g["unit"]) | (UnitConversion.alias == g["unit"])) &
                (UnitConversion.to_unit == g["target"])))
            if row:
                row.occurrences = (row.occurrences or 0) + count if row.status == "propuesta" else row.occurrences
                s.commit()
                continue
        proposal = proposer(g) if proposer else None
        if proposal is None and not g["known"]:
            continue                              # unidad desconocida sin IA: queda solo el motivo en el producto
        src = (proposal or {}).get("unit") or g["unit"]
        with session() as s:
            if s.scalar(select(UnitConversion).where(UnitConversion.from_unit == src, UnitConversion.to_unit == g["target"])):
                continue
            s.add(UnitConversion(
                from_unit=src, to_unit=g["target"], factor=(proposal or {}).get("factor") or 0, status="propuesta",
                source="ia" if proposal else "sistema", alias="" if g["known"] else g["unit"],
                rationale=(proposal or {}).get("rationale", ""), occurrences=count, created_by="procesamiento",
                example={k: g[k] for k in ("product_id", "attribute", "value", "doc", "quote") if k in g}))
            s.commit()
            created += 1
    return created
