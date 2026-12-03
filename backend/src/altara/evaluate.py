"""Evaluación contra data/expected/expected_results.json → output/eval_report.md.

Mide lo que pide la especificación: acierto de estado y categoría, faltantes,
conflictos y correcciones detectados, y — lo más importante — aprobados indebidos
(productos que debían ir a revisión y salieron aprobados).

CLI: python -m altara.evaluate   (evalúa output/records/*.json)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from altara import config
from altara.models import ProductRecord


def load_expected(path: Path | None = None) -> dict[str, dict]:
    path = path or config.path("expected")
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {p["product_id"]: p for p in data["products"]}


def _close(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


def evaluate(records: list[ProductRecord], expected: dict[str, dict]) -> dict:
    rows = []
    for r in records:
        e = expected.get(r.product_id)
        if e is None:
            continue
        attrs = {a.name: a for a in r.attributes}
        open_conf = sorted(c.attribute for c in r.conflicts if not c.resolved)
        corrected = {a.name: a.value for a in r.attributes if a.status == "corregido_por_aclaracion"}
        checks = {
            "status": r.status == e["status"],
            "category": r.category_id == e["category_id"],
            "category_changed": r.category_changed == e.get("category_changed", False),
            "missing": sorted(r.missing_required) == sorted(e.get("missing", [])),
            "conflicts": open_conf == sorted(e.get("conflicts", [])),
            "corrections": set(corrected) == set(e.get("corrections", {}))
                           and all(_close(corrected[k], v) for k, v in e.get("corrections", {}).items()),
            "reasons": sorted({x.code for x in r.reasons if x.code != "EVIDENCIA_INVALIDA"})
                       == sorted(set(e.get("reason_codes", []))),
            "attributes": all(k in attrs and _close(attrs[k].value, v) for k, v in e.get("attributes", {}).items()),
            "title": not any(bad.lower() in r.suggested_title.lower() for bad in e.get("title_must_not_contain", [])),
        }
        rows.append({"product_id": r.product_id, "expected": e["status"], "got": r.status, "checks": checks,
                     "note": e.get("note", "")})
    n = len(rows)
    hits = {k: sum(row["checks"][k] for row in rows) for k in (rows[0]["checks"] if rows else {})}
    return {
        "products": n,
        "status_hits": hits.get("status", 0),
        "false_approvals": sum(r["expected"] == "REVISION_HUMANA" and r["got"] == "APROBADO" for r in rows),
        "false_reviews": sum(r["expected"] == "APROBADO" and r["got"] == "REVISION_HUMANA" for r in rows),
        "hits": hits,
        "failures": [{"product_id": r["product_id"], "failed": [k for k, ok in r["checks"].items() if not ok],
                      "expected": r["expected"], "got": r["got"], "note": r["note"]}
                     for r in rows if not all(r["checks"].values())],
    }


LABELS = {
    "status": "Estado", "category": "Categoría", "category_changed": "Reclasificación", "missing": "Faltantes",
    "conflicts": "Conflictos", "corrections": "Correcciones", "reasons": "Motivos", "attributes": "Valores clave",
    "title": "Título sin datos superados",
}


def report(ev: dict, summary: dict) -> str:
    n = ev["products"] or 1
    lines = [
        "# Evaluación", "",
        f"Modo: **{summary.get('mode')}** · modelo: {summary.get('model')} · productos: {ev['products']}", "",
        "| Control | Aciertos |", "|---|---|",
    ]
    for k, label in LABELS.items():
        if k in ev["hits"]:
            lines.append(f"| {label} | {ev['hits'][k]}/{ev['products']} ({ev['hits'][k] / n:.0%}) |")
    lines += ["", f"- **Aprobados indebidos:** {ev['false_approvals']} (debe ser 0)",
              f"- Enviados a revisión sin necesidad: {ev['false_reviews']}",
              f"- Costo total: USD {summary.get('cost_usd', 0)} · por producto: USD {summary.get('cost_per_product', 0)}",
              ""]
    if ev["failures"]:
        lines += ["## Diferencias", "", "| Producto | Esperado | Obtenido | Controles que fallan |", "|---|---|---|---|"]
        for f in ev["failures"]:
            lines.append(f"| {f['product_id']} | {f['expected']} | {f['got']} | "
                         f"{', '.join(LABELS.get(x, x) for x in f['failed'])} |")
    else:
        lines.append("Sin diferencias con el resultado esperado.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="altara.evaluate")
    ap.add_argument("--output")
    ap.add_argument("--expected")
    args = ap.parse_args(argv)
    out = Path(args.output) if args.output else config.path("output")
    records = [ProductRecord.model_validate_json(p.read_text(encoding="utf-8"))
               for p in sorted((out / "records").glob("*.json"))]
    ev = evaluate(records, load_expected(Path(args.expected) if args.expected else None))
    text = report(ev, {"mode": records[0].mode if records else "-", "model": records[0].llm_usage.model if records else "-"})
    (out / "eval_report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if ev["false_approvals"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
