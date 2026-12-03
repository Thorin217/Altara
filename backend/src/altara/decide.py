"""Paso 7 · Decisión de control (R10) y confianza explicable.

El estado lo decide el código: cualquier motivo bloqueante → REVISION_HUMANA.
La confianza no decide nada; ordena la bandeja y explica cada descuento.
"""
from __future__ import annotations

from altara import config
from altara.models import ReviewReason

BLOCKING = {"FALTANTE_OBLIGATORIO", "CONFLICTO_NO_RESUELTO", "VOLTAJE_INCOMPATIBLE",
            "CATEGORIA_INCIERTA", "CONTENIDO_NO_VERIFICADO", "TITULO_ENGANOSO",
            "PROVEEDOR_EN_OBSERVACION", "REGLA_PERSONALIZADA",
            "UNIDAD_SIN_CONVERSION"}


def decide(reasons: list[ReviewReason]) -> str:
    return "REVISION_HUMANA" if any(r.code in BLOCKING for r in reasons) else "APROBADO"


def confidence(*, missing: int, conflicts: int, voltage: bool, category: str, misleading_title: bool,
               invalid_evidence: int, corrections: int, reclassified: bool, single_source: int,
               custom: int = 0) -> tuple[float, list[str]]:
    w = config.load()["rules"]["confidence"]
    value = w["start"]
    factors: list[str] = []

    def take(amount: float, why: str):
        nonlocal value
        if amount > 0:
            value -= amount
            factors.append(f"−{amount:.2f} · {why}")

    def n(k: int, one: str, many: str) -> str:
        return f"{k} {one if k == 1 else many}"

    take(missing * w["per_missing"], n(missing, "obligatorio sin dato", "obligatorios sin dato"))
    take(conflicts * w["per_conflict"], n(conflicts, "conflicto sin resolver", "conflictos sin resolver"))
    take(w["voltage"] if voltage else 0, "voltaje fuera del mercado")
    take(w["uncertain_category"] if category == "baja" else 0, "categoría sin respaldo claro")
    take(w["doubtful_category"] if category == "media" else 0, "categoría con respaldo débil")
    take(w["misleading_title"] if misleading_title else 0, "título del proveedor engañoso")
    take(invalid_evidence * w["per_invalid_evidence"], n(invalid_evidence, "cita descartada", "citas descartadas"))
    take(corrections * w["per_correction"], n(corrections, "corrección del proveedor", "correcciones del proveedor"))
    take(w["per_reclassification"] if reclassified else 0, "reclasificado")
    take(custom * w.get("per_custom_rule", 0.10), n(custom, "regla de contenido incumplida", "reglas de contenido incumplidas"))
    take(single_source * w["per_single_source_attribute"],
         n(single_source, "obligatorio con una sola fuente", "obligatorios con una sola fuente"))
    return round(min(1.0, max(0.0, value)), 2), factors
