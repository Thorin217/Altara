"""Orquestación del pipeline (pasos 1 → 8).

CLI:
    python -m altara.pipeline [--input DIR] [--no-llm] [--only P013]
    python -m altara.pipeline --dump-sources [--only P009]     # solo paso 1, para inspección

La API usa `process_package` en segundo plano para las cargas desde la interfaz.
"""
from __future__ import annotations

import argparse
import dataclasses
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from altara import config, content, decide, extract
from altara.ingest import Package, load_package
from altara.llm.client import LLMClient, LLMResult, LLMUnavailable
from altara.models import (
    AttributeValue, Conflict, LLMUsage, ProductRecord, ProductSources, ReviewReason,
)
from altara.normalize import fold, quantities, quote
from altara.llm import prompts
from altara.rules import classify as rules_classify
from altara.rules import custom as custom_rules
from altara.rules import unit_ai
from altara.rules.conflicts import resolve
from altara.rules.corrections import is_negation
from altara.rules.settings import RuleSet
from altara.rules.voltage import is_compatible_range
from altara.templates import CategoryTemplate, template_for
from altara.verify_content import unsupported_numbers
from altara.verify_evidence import verify

Progress = Callable[[int, int, str], None]

SOURCE_NAME = {"excel_titulo": "el título del proveedor", "excel_texto_libre": "el alta del proveedor",
               "excel_campo": "el alta del proveedor", "ficha_pdf": "la ficha técnica",
               "correo": "el correo del proveedor", "imagen": "la imagen"}


# --------------------------------------------------------------------------- controles de título
def misleading_title(sources: ProductSources, template: CategoryTemplate,
                     attrs: dict[str, AttributeValue]) -> Optional[ReviewReason]:
    """R02 · El título del proveedor anuncia una cifra que en la ficha es otra especificación
    (p. ej. potencia pico) y difiere del atributo validado de esa unidad."""
    aliases = config.load()["extraction"]["label_aliases"]
    rows = [f for f in sources.fragments if f.source_type == "ficha_pdf"]
    for value, unit, _, _, text in quantities(sources.base.supplier_title):
        specs = [a for a in template.attributes if a.type == "número" and a.unit == unit]
        if len(specs) != 1 or specs[0].name not in attrs:
            continue
        spec, validated = specs[0], attrs[specs[0].name]
        if abs(float(validated.value) - value) < 1e-9:
            continue
        own = [fold(x) for x in aliases.get(spec.name, [])]
        for row in rows:
            if fold(row.label or "") in own:
                continue
            if any(u == unit and abs(v - value) < 1e-9 for v, u, *_ in quantities(row.text)):
                return ReviewReason(
                    code="TITULO_ENGANOSO", rule="R02", attribute=spec.name,
                    message=(f"El título del proveedor anuncia {quote(text.upper() if unit == 'HP' else text)}, "
                             f"que en la ficha es {quote(row.text)}. {spec.label} validada: "
                             f"{content.display(validated)}."),
                )
    return None


def make_judge(llm: LLMClient, usage: list[LLMResult]):
    """Juez de IA para reglas en lenguaje natural. Un fallo de la IA no aprueba: deja la regla sin evaluar."""
    def judge(rule: custom_rules.CustomRule, ctx: custom_rules.Context):
        attrs = "\n".join(f"- {ctx.labels.get(n, n)}: {a.display}" for n, a in ctx.attrs.items())
        prompt = (f"Regla: {rule.config['instruction']}\n\n<producto>\nTítulo: {ctx.title}\n"
                  f"Descripción: {ctx.description}\nAtributos:\n{attrs}\n"
                  f"Textos del proveedor: {ctx.supplier_text}\n</producto>")
        try:
            res = llm.generate(step="extraction", product_id=ctx.product_id, system=prompts.JUDGE,
                               prompt=prompt, schema=custom_rules.IaVerdict)
        except Exception:
            return custom_rules.IaFailure(cumple=False, cita="",
                                          motivo="No se pudo evaluar con IA en este procesamiento; revísala a mano")
        usage.append(res)
        return res.data
    return judge


def make_unit_resolver(llm: LLMClient, usage: list[LLMResult], product_id: str, seen: dict):
    """La IA reconoce cómo viene escrita una unidad («lbs.» → lb); la conversión la sigue haciendo el código.
    `seen` guarda lo ya preguntado en el procesamiento (una consulta por forma de escribir)."""
    def resolver(token: str, target: str, quote_text: str) -> Optional[str]:
        key = fold(token)
        if key not in seen:
            try:
                unit, res = unit_ai.identify(token, target, quote_text, llm, product_id)
                usage.append(res)
            except Exception:
                unit = None
            seen[key] = {"unit": unit, "alias": token, "example": quote_text}
        return seen[key]["unit"]
    return resolver


# --------------------------------------------------------------------------- un producto
@dataclass
class ProductResult:
    record: ProductRecord
    usage: list[LLMResult] = field(default_factory=list)
    gaps: list[dict] = field(default_factory=list)


def process_product(sources: ProductSources, pkg: Package, ruleset: RuleSet, llm: LLMClient | None,
                    units_seen: dict | None = None) -> ProductResult:
    b = sources.base
    usage: list[LLMResult] = []
    notes: list[str] = []
    reasons: list[ReviewReason] = []
    frags = {f.fragment_id: f for f in sources.fragments}

    # Paso 2a · categoría
    if llm:
        cls, res = extract.classify_llm(sources, pkg.taxonomy, llm)
        usage.append(res)
        if cls.certainty == "baja":
            # La IA no respaldó su categoría con una cita válida: si las reglas la fijan con evidencia
            # clara (p. ej. la fila «Tipo» de la ficha), vale esa; si no, sigue incierta y va a revisión.
            by_rules = rules_classify.classify(sources, pkg.taxonomy)
            if by_rules.certainty == "alta":
                cls = dataclasses.replace(by_rules, note="La IA no citó la categoría; se fijó con la evidencia de la ficha.")
    else:
        cls = rules_classify.classify(sources, pkg.taxonomy)
    confirmed = ruleset.supplier_categories.get(fold(b.supplier))
    if cls.certainty == "baja" and (mapped := rules_classify.from_supplier_map(sources, pkg.taxonomy, confirmed)):
        cls = mapped
    category = pkg.taxonomy[cls.category_id]
    template = template_for(category)
    reclassified = not rules_classify.supplier_matches(b.supplier_category, category, confirmed)
    if why := ruleset.supervised.get(fold(b.supplier)):
        reasons.append(ReviewReason(code="PROVEEDOR_EN_OBSERVACION", rule="R10", message=why))
    if cls.certainty == "baja":
        reasons.append(ReviewReason(code="CATEGORIA_INCIERTA", rule="R01",
                                    message=cls.note or "Las fuentes no permiten fijar la categoría."))
    elif cls.note:
        notes.append(cls.note)

    # Paso 2b · candidatos
    ex = extract.extract_rules(sources, template)
    if llm:
        # Red de seguridad: la detección de conflictos no depende de que la IA liste todos los valores.
        # Se suman los candidatos de las reglas (sin duplicar); todos pasan por la misma verificación de cita.
        ai = extract.extract_llm(sources, template, llm)
        for name, cands in ex.candidates.items():
            have = {(c.fragment_id, str(c.value).strip().lower()) for c in ai.candidates.get(name, [])}
            ai.candidates.setdefault(name, []).extend(
                c for c in cands if (c.fragment_id, str(c.value).strip().lower()) not in have)
        ex = ai
    usage.extend(ex.usage)

    # Paso 3 · evidencia
    valid, rejected = verify(ex.candidates, sources.fragments)
    for r in rejected:
        notes.append(f"Dato descartado ({r.attribute} = {r.candidate.value}): {r.reason}.")

    # Paso 4 · reglas por atributo
    attrs: dict[str, AttributeValue] = {}
    conflicts: list[Conflict] = []
    corrections = single_source = 0
    trusted = sources.email_matches_product is not False
    resolver = make_unit_resolver(llm, usage, b.product_id, units_seen if units_seen is not None else {}) if llm else None
    gaps: dict[str, list] = {}
    for spec in template.attributes:
        rz = resolve(spec, valid.get(spec.name, []), frags, ruleset.liters_per_ft3, trusted, unit_resolver=resolver)
        notes.extend(rz.notes)
        if rz.gaps:
            gaps[spec.name] = rz.gaps
        if rz.conflict:
            conflicts.append(rz.conflict)
        if rz.value:
            attrs[spec.name] = rz.value
            corrections += rz.corrected
            single_source += spec.required and rz.sources == 1
    open_conflicts = [c for c in conflicts if not c.resolved]
    for c in open_conflicts:
        spec = next(a for a in template.attributes if a.name == c.attribute)
        values = " · ".join(f"{content.display(x)} según {SOURCE_NAME[x.evidence[0].source_type]}" for x in c.candidates)
        reasons.append(ReviewReason(code="CONFLICTO_NO_RESUELTO", rule="R04", attribute=c.attribute,
                                    message=f"{spec.label}: las fuentes no coinciden — {values}. "
                                            "No hay aclaración posterior del proveedor."))

    in_conflict = {c.attribute for c in open_conflicts}
    missing = [a.name for a in template.attributes if a.required and a.name not in attrs and a.name not in in_conflict]
    # R07 · el dato está, pero en una unidad que no se puede convertir: se dice tal cual, no «ninguna fuente lo indica».
    for name, items in gaps.items():
        spec = next(a for a in template.attributes if a.name == name)
        g = items[0]
        said = f"{g.doc} indica {quote(g.value)}"
        why = (f"no hay conversión {g.unit} → {g.target} aprobada" if g.known
               else f"la unidad «{g.unit}» no se reconoce")
        if name in attrs:
            msg = f"{spec.label}: {said}, pero {why}; no se pudo comparar con {content.display(attrs[name])}."
        else:
            msg = f"{spec.label}: {said}, pero {why}; no se publica sin convertir a {g.target}."
        if spec.required:
            reasons.append(ReviewReason(code="UNIDAD_SIN_CONVERSION", rule="R07", attribute=name, message=msg))
        else:
            notes.append(msg)
    for name in missing:
        if name in gaps:
            continue
        spec = next(a for a in template.attributes if a.name == name)
        said = next((f for f in sources.fragments if is_negation(f.text) and
                     any(w in fold(f.text) for w in fold(spec.label).split() if len(w) > 3)), None)
        msg = f"{spec.label}: ninguna fuente lo indica; no se completa sin respaldo."
        if said:
            msg += f" El proveedor escribe: {quote(said.text)}."
        reasons.append(ReviewReason(code="FALTANTE_OBLIGATORIO", rule="R05", attribute=name, message=msg))

    voltage_bad = False
    if "voltaje" in attrs:
        ok = is_compatible_range(str(attrs["voltaje"].value), *ruleset.voltage)
        if ok is False:
            voltage_bad = True
            lo, hi = ruleset.voltage
            reasons.append(ReviewReason(code="VOLTAJE_INCOMPATIBLE", rule="R08", attribute="voltaje",
                                        message=f"Opera a {attrs['voltaje'].value}; el mercado es de "
                                                f"{lo:g}–{hi:g} V."))

    mis = misleading_title(sources, template, attrs)
    if mis:
        reasons.append(mis)
    if rejected:
        reasons.append(ReviewReason(code="EVIDENCIA_INVALIDA", rule="R03",
                                    message=f"{len(rejected)} dato(s) descartado(s) porque la cita no coincide "
                                            "con el documento."))

    # Paso 5 · contenido
    title = content.title(b.brand, b.model, template, attrs, ruleset.title_max)
    for a in attrs.values():
        if a.status == "corregido_por_aclaracion" and a.source_value and \
                any(fold(a.source_value).replace(" ", "") in fold(b.supplier_title).replace(" ", "") for _ in [0]):
            notes.append(f"El título del proveedor decía {a.source_value}; el título sugerido usa el valor corregido.")
    standard = content.standard_description(title, template, attrs)
    description = standard
    if llm:
        try:
            text, res = content.llm_description(b.product_id, title, template, attrs, notes, llm)
            usage.append(res)
            # Paso 6 · cada número de la descripción debe existir en los atributos
            allowed = [title] + [content.display(a) for a in attrs.values()] + notes
            bad = unsupported_numbers(text, allowed)
            if bad:
                notes.append(f"La descripción generada mencionaba {', '.join(bad)}, que no está en los atributos; "
                             "se usó la descripción estándar.")
            else:
                description = text
        except LLMUnavailable:
            pass

    # Reglas creadas por Arcadia en la interfaz (mismo evaluador que la vista previa).
    custom_blocking = 0
    if ruleset.custom:
        ctx = custom_rules.Context(
            product_id=b.product_id, category_id=category.category_id, supplier=b.supplier, title=title,
            description=description, supplier_text=f"{b.supplier_title}. {b.free_text}",
            attrs={n: custom_rules.Attr(a.value, a.unit, content.display(a)) for n, a in attrs.items()},
            labels={a.name: a.label for a in template.attributes})
        judge = make_judge(llm, usage) if llm else None
        findings, extra_notes = custom_rules.run(ruleset.custom, ctx, judge)
        notes.extend(extra_notes)
        for f in findings:
            if f.blocking:
                custom_blocking += 1
                reasons.append(ReviewReason(code="REGLA_PERSONALIZADA", rule=f.rule.rule_id,
                                            message=f"{f.rule.topic}: {f.message}"))
            else:
                notes.append(f"{f.rule.rule_id} · {f.rule.topic}: {f.message}")

    # Reglas desactivadas por el administrador: el motivo queda como nota, no bloquea.
    kept = []
    for r in reasons:
        if ruleset.is_active(r.rule):
            kept.append(r)
        else:
            notes.append(f"{r.rule} desactivada: {r.message}")
    reasons = kept

    # Paso 7 · decisión
    status = decide.decide(reasons)
    conf, factors = decide.confidence(
        missing=len(missing), conflicts=len(open_conflicts), voltage=voltage_bad, category=cls.certainty,
        misleading_title=mis is not None, invalid_evidence=len(rejected), corrections=corrections,
        reclassified=reclassified, single_source=single_source, custom=custom_blocking,
    )

    total = LLMUsage()
    if usage:
        total = LLMUsage(
            input_tokens=sum(u.input_tokens for u in usage), output_tokens=sum(u.output_tokens for u in usage),
            cost_usd=round(sum(max(u.cost_usd, 0) for u in usage), 6),
            model=usage[-1].model, latency_ms=sum(u.latency_ms for u in usage),
        )
    record = ProductRecord(
        product_id=b.product_id, supplier=b.supplier, sku=b.sku, brand=b.brand, model=b.model,
        supplier_title=b.supplier_title, supplier_category=b.supplier_category,
        category_id=category.category_id, category_path=category.path.replace(" > ", " › "),
        category_evidence=rules_classify.evidence_text(cls.evidence), category_changed=reclassified,
        suggested_title=title, description=description,
        attributes=list(attrs.values()), missing_required=missing, conflicts=conflicts,
        status=status, reasons=reasons, notes=list(dict.fromkeys(notes)), confidence=conf,
        confidence_factors=factors, llm_usage=total, invalid_evidence_count=len(rejected),
        source_docs=sorted({f.doc_id if "!" not in f.doc_id else (pkg.excel_name or config.load()["input_files"]["excel"])
                            for f in sources.fragments}),
        mode="llm" if llm else "no-llm",
    )
    return ProductResult(record, usage, [
        {"product_id": b.product_id, "attribute": g.attribute, "value": g.value, "unit": g.unit, "target": g.target,
         "known": g.known, "doc": g.doc, "quote": g.quote} for items in gaps.values() for g in items])


# --------------------------------------------------------------------------- paquete completo
@dataclass
class RunOutput:
    records: list[ProductRecord]
    summary: dict
    unit_gaps: list[dict] = field(default_factory=list)       # valores en unidades sin conversión
    unit_aliases: dict = field(default_factory=dict)          # formas de escribir reconocidas por la IA


def summarize(records: list[ProductRecord], pkg: Package, mode: str, model: str) -> dict:
    by_cat: dict[str, dict] = {}
    by_reason: dict[str, int] = {}
    for r in records:
        c = by_cat.setdefault(r.category_id, {"category": r.category_path, "APROBADO": 0, "REVISION_HUMANA": 0})
        c[r.status] += 1
        for x in r.reasons:
            by_reason[x.code] = by_reason.get(x.code, 0) + 1
    tin = sum(r.llm_usage.input_tokens for r in records)
    tout = sum(r.llm_usage.output_tokens for r in records)
    cost = sum(r.llm_usage.cost_usd for r in records)
    n = len(records) or 1
    per_month = config.load()["projection"]["products_per_month"]
    return {
        "mode": mode, "model": model, "products": len(records),
        "approved": sum(r.status == "APROBADO" for r in records),
        "review": sum(r.status == "REVISION_HUMANA" for r in records),
        "by_category": by_cat, "by_reason": by_reason,
        "corrections": sum(a.status == "corregido_por_aclaracion" for r in records for a in r.attributes),
        "conversions": sum(a.status == "convertido" for r in records for a in r.attributes),
        "reclassified": sum(r.category_changed for r in records),
        "invalid_evidence": sum(r.invalid_evidence_count for r in records),
        "tokens_in": tin, "tokens_out": tout, "cost_usd": round(cost, 6),
        "cost_per_product": round(cost / n, 6),
        "latency_ms_avg": round(sum(r.llm_usage.latency_ms for r in records) / n),
        "projection": {"products_per_month": per_month, "cost_usd": round(cost / n * per_month, 2)},
        "warnings": pkg.warnings,
    }


def process_package(pkg: Package, *, use_llm: bool, ruleset: RuleSet | None = None, only: str | None = None,
                    progress: Progress | None = None) -> RunOutput:
    ruleset = ruleset or RuleSet()
    llm = None
    if use_llm:
        llm = LLMClient()
        if not llm.enabled:
            raise LLMUnavailable("No hay credenciales de IA configuradas (GEMINI_API_KEY u OPENAI_API_KEY).")
    products = [p for p in pkg.products if not only or p.base.product_id == only]
    gaps: list[dict] = []
    seen: dict = {}
    # Con IA, casi todo el tiempo es espera de red: varios productos a la vez. El RPM lo respeta el cliente.
    workers = max(1, int(os.environ.get("ALTARA_WORKERS") or config.load()["llm"].get("workers", 4))) if llm else 1
    results: list[ProductResult | None] = [None] * len(products)
    done = 0
    if progress:
        progress(0, len(products), products[0].base.product_id if products else "")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(process_product, p, pkg, ruleset, llm, seen): i for i, p in enumerate(products)}
        for fut in as_completed(futures):
            i = futures[fut]
            results[i] = fut.result()
            done += 1
            if progress:
                progress(done, len(products), products[i].base.product_id)
    records: list[ProductRecord] = [r.record for r in results]
    for r in results:
        gaps.extend(r.gaps)
    if progress:
        progress(len(products), len(products), "")
    mode = "llm" if llm else "no-llm"
    model = llm.model_for("extraction") if llm else "none"
    aliases = {v["alias"]: {"unit": v["unit"], "example": v["example"]} for v in seen.values() if v["unit"]}
    return RunOutput(records, summarize(records, pkg, mode, model), gaps, aliases)


def write_outputs(out: RunOutput, output_dir: Path) -> None:
    rec_dir = output_dir / "records"
    rec_dir.mkdir(parents=True, exist_ok=True)
    for old in rec_dir.glob("*.json"):
        old.unlink()
    for r in out.records:
        (rec_dir / f"{r.product_id}.json").write_text(
            json.dumps(r.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    with open(output_dir / "summary.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["product_id", "supplier", "category_id", "status", "reasons", "missing", "conflicts",
                    "corrections", "confidence", "suggested_title", "tokens_in", "tokens_out", "cost_usd"])
        for r in out.records:
            w.writerow([r.product_id, r.supplier, r.category_id, r.status,
                        " ".join(x.code for x in r.reasons), " ".join(r.missing_required),
                        " ".join(c.attribute for c in r.conflicts if not c.resolved),
                        " ".join(a.name for a in r.attributes if a.status == "corregido_por_aclaracion"),
                        r.confidence, r.suggested_title, r.llm_usage.input_tokens, r.llm_usage.output_tokens,
                        r.llm_usage.cost_usd])


# --------------------------------------------------------------------------- CLI
def dump_sources(only: str | None) -> None:
    pkg = load_package()
    for w in pkg.warnings:
        print(f"[aviso] {w}", file=sys.stderr)
    for p in pkg.products:
        if only and p.base.product_id != only:
            continue
        print(json.dumps(p.model_dump(mode="json"), ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="altara.pipeline")
    ap.add_argument("--input")
    ap.add_argument("--output")
    ap.add_argument("--no-llm", action="store_true", help="extracción por reglas y descripción estándar")
    ap.add_argument("--only", help="procesa un solo producto, p. ej. P013")
    ap.add_argument("--dump-sources", action="store_true", help="muestra los fragmentos de evidencia y sale")
    ap.add_argument("--no-db", action="store_true", help="no guarda la corrida en la base de datos")
    args = ap.parse_args(argv)

    if args.dump_sources:
        dump_sources(args.only)
        return 0

    from altara import jobs   # importa la base solo si hace falta

    output_dir = Path(args.output) if args.output else config.path("output")
    try:
        result = jobs.run_now(input_dir=args.input, use_llm=not args.no_llm, only=args.only,
                              output_dir=output_dir, save=not args.no_db)
    except LLMUnavailable as e:
        print(f"{e} Usa --no-llm para la línea base sin IA.", file=sys.stderr)
        return 2
    s = result.summary
    print(f"{s['products']} productos · {s['approved']} aprobados · {s['review']} a revisión · "
          f"modo {s['mode']} · costo USD {s['cost_usd']}")
    if "evaluation" in s:
        e = s["evaluation"]
        print(f"Evaluación: estados {e['status_hits']}/{e['products']} · aprobados indebidos {e['false_approvals']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
