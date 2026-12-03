"""Paso 4 · Motor de reglas (código). Cada módulo implementa una regla de publicación.

APPLICATION describe, para la interfaz, cómo se aplica cada regla del Excel y qué
efecto tiene sobre el producto. Una regla del Excel sin entrada aquí se muestra como
«Sin aplicar», para que nunca parezca cubierta si no lo está.
"""
from __future__ import annotations

from altara import config

# efecto: bloquea (envía a revisión) · corrige (cambia un dato con trazabilidad)
#         controla (descarta lo no respaldado) · informa (solo anota)
APPLICATION: dict[str, tuple[str, str]] = {
    "R01": ("bloquea", "La categoría se elige solo entre las de la taxonomía. Si difiere de la del proveedor "
                       "se marca «Reclasificado»; si la ficha no la respalda, el producto va a revisión."),
    "R02": ("corrige", "El título se arma con tipo, marca, modelo y un atributo verificado, en máximo "
                       "{title_max} caracteres. No se reutilizan datos del proveedor que no coinciden con las fuentes."),
    "R03": ("controla", "Cada valor debe venir con una cita textual que se comprueba contra el documento. "
                        "Si la cita no aparece, el valor se descarta."),
    "R04": ("bloquea", "Si dos fuentes dan valores distintos y no hay corrección del proveedor, el producto va a "
                       "revisión con ambos valores y sus citas."),
    "R05": ("bloquea", "Si falta un atributo obligatorio de la categoría, el producto va a revisión. "
                       "Nunca se completa un valor sin fuente."),
    "R06": ("corrige", "Un correo posterior que nombra el producto y el dato reemplaza el valor anterior. "
                       "Se conservan el valor previo, el correo y su fecha."),
    "R07": ("corrige", "Las conversiones de unidades son exactas y muestran el valor original y la fórmula "
                       "(por ejemplo, 510 L ÷ 28.3168 = 18.0 ft³)."),
    "R08": ("bloquea", "Los equipos que no funcionan entre {v_min} y {v_max} V van a revisión."),
    "R09": ("controla", "La descripción se redacta solo con atributos validados y cada número se comprueba. "
                        "Si algo no coincide, se usa una descripción estándar."),
    "R10": ("informa", "Cada producto muestra su estado y los motivos, con la regla que origina cada uno."),
}


def application(rule_id: str) -> tuple[str, str]:
    effect, text = APPLICATION.get(rule_id, ("sin_aplicar", "Esta regla aún no tiene control automático."))
    rules = config.load()["rules"]
    return effect, text.format(
        title_max=rules["title_max_chars"],
        v_min=rules["market_voltage"]["min"],
        v_max=rules["market_voltage"]["max"],
    )
