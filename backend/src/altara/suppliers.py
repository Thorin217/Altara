"""Calificación de proveedores con los resultados de sus productos.

Índice 0–100 = 60 % aprobados sin intervención + 40 % confianza media. El nivel sale
de umbrales que fija un administrador. Lo que se mide es la calidad de la
información que envía el proveedor, no la del producto.

Se usa la última corrida terminada de cada paquete, para no contar dos veces un
paquete reprocesado. El nivel puede tener efecto en la siguiente corrida: con la
opción activada, un proveedor nivel C pasa a revisión completa.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

DEFAULT_SETTINGS = {"level_a": 85, "level_b": 65, "min_products": 3, "review_level_c": False}

ISSUES = [  # clave, etiqueta, cómo se cuenta en un registro
    ("missing", "Datos obligatorios faltantes"),
    ("conflicts", "Datos que se contradicen"),
    ("corrections", "Correcciones posteriores"),
    ("misleading", "Títulos engañosos"),
    ("voltage", "Voltaje fuera del mercado"),
    ("reclassified", "Categoría distinta a la de Altara"),
]


@dataclass
class SupplierScore:
    name: str
    products: int = 0
    approved: int = 0
    review: int = 0
    rejected: int = 0               # rechazados por un revisor
    confidence_sum: float = 0.0
    issues: dict[str, int] = field(default_factory=lambda: {k: 0 for k, _ in ISSUES})
    categories: dict[str, int] = field(default_factory=dict)
    # nombre de categoría del proveedor → (categoría Altara más reciente, ¿contó como reclasificación?)
    supplier_categories: dict[str, tuple[str, bool]] = field(default_factory=dict)

    @property
    def approval_rate(self) -> float:
        return self.approved / self.products if self.products else 0.0

    @property
    def avg_confidence(self) -> float:
        return self.confidence_sum / self.products if self.products else 0.0

    @property
    def index(self) -> int | None:
        if not self.products:
            return None
        return round(100 * (0.6 * self.approval_rate + 0.4 * self.avg_confidence))

    def add(self, rec: dict, decision: str | None = None) -> None:
        self.products += 1
        self.approved += rec["status"] == "APROBADO"
        self.review += rec["status"] == "REVISION_HUMANA"
        self.rejected += decision == "rechazar"
        self.confidence_sum += float(rec.get("confidence") or 0)
        codes = [r["code"] for r in rec.get("reasons", [])]
        self.issues["missing"] += len(rec.get("missing_required", []))
        self.issues["conflicts"] += sum(1 for c in rec.get("conflicts", []) if not c.get("resolved"))
        self.issues["corrections"] += sum(a.get("status") == "corregido_por_aclaracion" for a in rec.get("attributes", []))
        self.issues["misleading"] += "TITULO_ENGANOSO" in codes
        self.issues["voltage"] += "VOLTAJE_INCOMPATIBLE" in codes
        self.issues["reclassified"] += bool(rec.get("category_changed"))
        leaf = (rec.get("category_path") or "").split(" › ")[-1]
        self.categories[leaf] = self.categories.get(leaf, 0) + 1
        if rec.get("supplier_category"):
            self.supplier_categories[rec["supplier_category"]] = (rec.get("category_id", ""), bool(rec.get("category_changed")))


def level(score: SupplierScore, settings: dict) -> str | None:
    """A · B · C, o None si aún no hay productos suficientes para calificar."""
    if score.products < settings["min_products"] or score.index is None:
        return None
    if score.index >= settings["level_a"]:
        return "A"
    return "B" if score.index >= settings["level_b"] else "C"


def main_issues(score: SupplierScore, limit: int = 3) -> list[dict]:
    labels = dict(ISSUES)
    ranked = sorted(((k, n) for k, n in score.issues.items() if n), key=lambda kv: -kv[1])
    return [{"key": k, "label": labels[k], "count": n} for k, n in ranked[:limit]]


def aggregate(records: list[tuple[dict, str | None]]) -> dict[str, SupplierScore]:
    out: dict[str, SupplierScore] = {}
    for rec, decision in records:
        out.setdefault(rec["supplier"], SupplierScore(rec["supplier"])).add(rec, decision)
    return out


def score_out(score: SupplierScore, settings: dict) -> dict:
    return {
        "products": score.products, "approved": score.approved, "review": score.review, "rejected": score.rejected,
        "approval_rate": round(score.approval_rate, 3), "avg_confidence": round(score.avg_confidence, 3),
        "index": score.index, "level": level(score, settings), "issues": score.issues,
        "main_issues": main_issues(score), "categories": score.categories,
    }


def supervision_reason(policy: str, score: SupplierScore | None, settings: dict) -> str | None:
    """Motivo para revisar todo lo del proveedor en la próxima corrida, o None."""
    if policy == "revisar_todo":
        return "Un administrador marcó a este proveedor para revisar todos sus productos."
    if policy == "auto" and settings.get("review_level_c") and score and level(score, settings) == "C":
        return (f"Proveedor nivel C (índice {score.index}/100 en sus envíos anteriores): "
                "se revisan todos sus productos.")
    return None


__all__ = ["DEFAULT_SETTINGS", "ISSUES", "SupplierScore", "aggregate", "level", "main_issues", "score_out",
           "supervision_reason", "asdict"]
