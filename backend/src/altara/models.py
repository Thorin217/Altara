"""Contratos de datos (fuente única de verdad, compartida con el frontend).

La sección 7 de la especificación define ``ProductRecord`` y sus piezas. Aquí se
agregan, marcados como EXTENSIÓN, los campos que pidieron las notas de diseño de
Altara ("Campos propuestos") y los modelos internos de ingesta.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

SourceType = Literal["excel_titulo", "excel_texto_libre", "excel_campo", "ficha_pdf", "correo", "imagen"]
AttributeStatus = Literal["ok", "corregido_por_aclaracion", "convertido", "en_conflicto"]
ReasonCode = Literal[
    "FALTANTE_OBLIGATORIO",
    "CONFLICTO_NO_RESUELTO",
    "VOLTAJE_INCOMPATIBLE",
    "CATEGORIA_INCIERTA",
    "CONTENIDO_NO_VERIFICADO",
    "TITULO_ENGANOSO",
    "EVIDENCIA_INVALIDA",
    "AMBIGUEDAD",
    "PROVEEDOR_EN_OBSERVACION",
    "REGLA_PERSONALIZADA",
    "UNIDAD_SIN_CONVERSION",
]
Status = Literal["APROBADO", "REVISION_HUMANA"]


# ---------------------------------------------------------------------------
# Ingesta (pasos 1): todo lo que entra al pipeline es un fragmento citable.
# ---------------------------------------------------------------------------
class Fragment(BaseModel):
    """Unidad mínima de evidencia. El LLM solo puede citar fragmentos."""

    fragment_id: str                 # "F01", "F02"... estable dentro de un producto
    product_id: str
    source_type: SourceType
    doc_id: str                      # "Orbit_Fichas_02.pdf", "Productos_Base!H10", "Correo_P009.txt"
    location: str                    # "bloque P009 / fila Capacidad", "cuerpo línea 1"
    text: str                        # texto literal del fragmento
    label: Optional[str] = None      # nombre de la especificación en el PDF ("Capacidad")
    doc_date: Optional[str] = None   # ISO yyyy-mm-dd, si se conoce


class Category(BaseModel):
    category_id: str
    path: str                        # "Electrónica > Computación > Monitores"
    leaf: str                        # "Monitores"
    required: list[str]
    optional: list[str]

    @property
    def all_attributes(self) -> list[str]:
        return self.required + self.optional


class PublicationRule(BaseModel):
    rule_id: str
    topic: str
    text: str


class ProductBase(BaseModel):
    """Fila de Productos_Base. Título y texto libre también son fuentes."""

    product_id: str
    row: int                         # fila de Excel (para citar la celda)
    supplier: str
    sku: str
    brand: str
    model: str
    supplier_title: str
    supplier_category: str
    free_text: str
    list_price_usd: Optional[float] = None   # contexto; no se usa para decidir
    datasheet: Optional[str] = None
    clarification: Optional[str] = None


class EmailMessage(BaseModel):
    doc_id: str
    sender: str
    date: Optional[str]              # ISO
    subject: str
    body_lines: list[str]


class ProductSources(BaseModel):
    """Todo lo que se sabe de un producto antes de que intervenga la IA."""

    base: ProductBase
    fragments: list[Fragment]
    email_matches_product: Optional[bool] = None  # validación SKU/modelo del correo


# ---------------------------------------------------------------------------
# Contrato de salida (sección 7)
# ---------------------------------------------------------------------------
class Evidence(BaseModel):
    source_type: SourceType
    doc_id: str
    location: str
    quote: str
    doc_date: Optional[str] = None


class AttributeValue(BaseModel):
    name: str
    value: str | float | int | bool
    unit: Optional[str] = None
    source_value: Optional[str] = None
    conversion: Optional[str] = None
    evidence: list[Evidence]
    status: AttributeStatus
    correction_note: Optional[str] = None
    complement: Optional[str] = None  # EXTENSIÓN: "+ pulso", "+ 21 h estuche" (se muestra, no se compara)


class Conflict(BaseModel):
    attribute: str
    candidates: list[AttributeValue]
    resolved: bool
    resolution: Optional[str] = None


class ReviewReason(BaseModel):
    code: ReasonCode
    rule: str
    message: str
    attribute: Optional[str] = None  # EXTENSIÓN (diseño): resalta la fila del atributo


class HumanDecision(BaseModel):
    decision: Literal["aprobar", "rechazar", "editar"]
    user: str
    ts: str
    comment: str = ""
    chosen_values: dict[str, str] = Field(default_factory=dict)  # EXTENSIÓN: conflicto resuelto por el revisor
    filled_values: dict[str, dict] = Field(default_factory=dict)  # dato completado por el revisor, con su fuente


class LLMUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    model: str = "none"
    latency_ms: int = 0


class ProductRecord(BaseModel):
    product_id: str
    supplier: str
    sku: str
    brand: str
    model: str
    supplier_title: str
    supplier_category: str
    category_id: str
    category_path: str
    category_evidence: str
    category_changed: bool
    suggested_title: str = Field(max_length=90)
    description: str
    attributes: list[AttributeValue]
    missing_required: list[str]
    conflicts: list[Conflict]
    status: Status
    reasons: list[ReviewReason]
    notes: list[str]
    confidence: float = Field(ge=0, le=1)
    llm_usage: LLMUsage
    human_decision: Optional[HumanDecision] = None
    invalid_evidence_count: int = 0          # EXTENSIÓN (diseño): citas descartadas
    source_docs: list[str] = Field(default_factory=list)  # EXTENSIÓN (diseño): «Abrir original»
    confidence_factors: list[str] = Field(default_factory=list)  # EXTENSIÓN: por qué la confianza no es 1
    mode: Literal["llm", "no-llm"] = "no-llm"                     # EXTENSIÓN: cómo se extrajo
