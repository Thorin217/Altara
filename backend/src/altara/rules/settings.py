"""Reglas vigentes para una corrida: cuáles están activas y con qué parámetros.

Los valores por defecto vienen de config.yaml; lo que el administrador cambia en
«Reglas de contenido» se guarda en la base y se pasa al pipeline como RuleSet.
Una regla que bloquea y está desactivada deja una nota en el producto en vez de
enviarlo a revisión, para que el efecto de desactivarla quede a la vista.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from altara import config

# Parámetros editables por regla: clave → (etiqueta, unidad, mínimo, máximo).
PARAMETERS: dict[str, dict[str, tuple[str, str, float, float]]] = {
    "R02": {"title_max_chars": ("Largo máximo del título", "caracteres", 30, 200)},
    "R07": {"liters_per_ft3": ("Litros por pie cúbico", "L", 1, 100)},
    "R08": {"v_min": ("Voltaje mínimo del mercado", "V", 50, 260),
            "v_max": ("Voltaje máximo del mercado", "V", 50, 260)},
}

# Reglas que sostienen la trazabilidad: se pueden ajustar, no desactivar.
LOCKED = {"R03", "R10"}


def default_params() -> dict[str, dict[str, float]]:
    rules = config.load()["rules"]
    return {
        "R02": {"title_max_chars": rules["title_max_chars"]},
        "R07": {"liters_per_ft3": rules["liters_per_ft3"]},
        "R08": {"v_min": rules["market_voltage"]["min"], "v_max": rules["market_voltage"]["max"]},
    }


@dataclass
class RuleSet:
    active: dict[str, bool] = field(default_factory=dict)
    params: dict[str, dict[str, float]] = field(default_factory=default_params)
    # proveedor (plegado) → {categoría del proveedor (plegada): category_id}, confirmadas en «Proveedores»
    supplier_categories: dict[str, dict[str, str]] = field(default_factory=dict)
    # proveedor (plegado) → motivo por el que se revisan todos sus productos
    supervised: dict[str, str] = field(default_factory=dict)
    # reglas creadas en la interfaz (solo las activas)
    custom: list = field(default_factory=list)

    def is_active(self, rule_id: str) -> bool:
        return rule_id in LOCKED or self.active.get(rule_id, True)

    @property
    def title_max(self) -> int:
        return int(self.params["R02"]["title_max_chars"])

    @property
    def liters_per_ft3(self) -> float:
        return float(self.params["R07"]["liters_per_ft3"])

    @property
    def voltage(self) -> tuple[float, float]:
        return float(self.params["R08"]["v_min"]), float(self.params["R08"]["v_max"])

    def snapshot(self) -> dict:
        return {"active": dict(self.active), "params": self.params,
                "supplier_categories": sum(len(v) for v in self.supplier_categories.values()),
                "supervised": sorted(self.supervised),
                "custom": [{"rule_id": r.rule_id, "kind": r.kind, "effect": r.effect, "config": r.config}
                           for r in self.custom]}
