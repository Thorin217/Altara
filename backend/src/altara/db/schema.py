"""Persistencia: corridas del pipeline, registros por producto y decisiones humanas.

El registro completo se guarda como JSON (es el contrato ProductRecord); las
columnas sueltas existen solo para filtrar y ordenar la bandeja.
Los JSON de output/records siguen siendo el entregable reproducible; la base es
lo que consume la interfaz y lo único que guarda las decisiones humanas.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="revisor")   # revisor | admin
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Package(Base):
    """Paquete de un proveedor: Excel de alta, fichas técnicas y aclaraciones."""
    __tablename__ = "packages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    path: Mapped[str] = mapped_column(String(500))            # carpeta con los archivos
    origin: Mapped[str] = mapped_column(String(16), default="carga")   # ejemplo | carga
    uploaded_by: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    files: Mapped[list] = mapped_column(JSON, default=list)   # [{name, kind, size}]
    products: Mapped[int] = mapped_column(Integer, default=0)
    suppliers: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    history: Mapped[list] = mapped_column(JSON, default=list)   # [{ts, user, files, products}] documentos agregados después


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    package_id: Mapped[int | None] = mapped_column(ForeignKey("packages.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_by: Mapped[str] = mapped_column(String(128), default="")
    mode: Mapped[str] = mapped_column(String(16))            # llm | no-llm
    model: Mapped[str] = mapped_column(String(64), default="none")
    state: Mapped[str] = mapped_column(String(16), default="queued")   # queued | running | done | failed
    done: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    current: Mapped[str] = mapped_column(String(16), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)          # totales, costo, evaluación


class RuleSetting(Base):
    """Regla de publicación tal como la administra Arcadia (texto, activa, parámetros).
    kind = sistema (R01–R10, control en código) · rango · obligatorio · prohibidas · ia (creadas en la interfaz)."""
    __tablename__ = "rule_settings"
    rule_id: Mapped[str] = mapped_column(String(8), primary_key=True)
    topic: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    kind: Mapped[str] = mapped_column(String(16), default="sistema")
    config: Mapped[dict] = mapped_column(JSON, default=dict)      # parámetros de una regla creada en la interfaz
    effect: Mapped[str] = mapped_column(String(16), default="")   # bloquea | informa (reglas creadas)
    updated_by: Mapped[str] = mapped_column(String(128), default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RuleChange(Base):
    __tablename__ = "rule_changes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rule_id: Mapped[str] = mapped_column(String(8), index=True)
    user: Mapped[str] = mapped_column(String(128))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    change: Mapped[str] = mapped_column(Text)


class Record(Base):
    __tablename__ = "records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    category_id: Mapped[str] = mapped_column(String(16), index=True)
    supplier: Mapped[str] = mapped_column(String(128))
    confidence: Mapped[float] = mapped_column(Float)
    data: Mapped[dict] = mapped_column(JSON)                 # ProductRecord completo


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[str] = mapped_column(String(16), index=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    decision: Mapped[str] = mapped_column(String(16))        # aprobar | rechazar | editar
    user: Mapped[str] = mapped_column(String(128))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    chosen_values: Mapped[dict] = mapped_column(JSON, default=dict)
    filled_values: Mapped[dict] = mapped_column(JSON, default=dict)   # {atributo: {value, source, note}}
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Supplier(Base):
    """Proveedor. El nivel (A/B/C) se calcula con sus corridas; la política la puede fijar un administrador."""
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    policy: Mapped[str] = mapped_column(String(16), default="auto")   # auto | normal | revisar_todo
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_by: Mapped[str] = mapped_column(String(128), default="")


class SupplierCategoryMap(Base):
    """«Pantallas» de Nexa = Smart TV. Confirmada por un revisor o un administrador."""
    __tablename__ = "supplier_category_maps"
    __table_args__ = (UniqueConstraint("supplier", "supplier_category_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    supplier: Mapped[str] = mapped_column(String(128), index=True)
    supplier_category: Mapped[str] = mapped_column(String(128))
    supplier_category_key: Mapped[str] = mapped_column(String(128))   # plegada, para comparar
    category_id: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual | revisor
    created_by: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ColumnMapping(Base):
    """Cómo leer un Excel con otras columnas. Se reutiliza cuando llega otro con los mismos encabezados."""
    __tablename__ = "column_mappings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signature: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    sheet: Mapped[str] = mapped_column(String(128))
    mapping: Mapped[dict] = mapped_column(JSON)            # campo → encabezado
    headers: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CategoryRow(Base):
    """Categoría de la taxonomía maestra de Altara (sembrada desde el Excel, editable)."""
    __tablename__ = "categories"
    category_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    levels: Mapped[list] = mapped_column(JSON)              # ["Electrónica", "Televisión", "Smart TV"]
    required: Mapped[list] = mapped_column(JSON, default=list)
    optional: Mapped[list] = mapped_column(JSON, default=list)
    strong: Mapped[list] = mapped_column(JSON, default=list)
    weak: Mapped[list] = mapped_column(JSON, default=list)
    supplier_aliases: Mapped[list] = mapped_column(JSON, default=list)
    title_type: Mapped[str] = mapped_column(String(64), default="")
    title_differentiator: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(default=True)
    updated_by: Mapped[str] = mapped_column(String(128), default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AttributeRow(Base):
    """Atributo del catálogo: tipo, unidad, cómo se llama en las fichas y en el texto libre."""
    __tablename__ = "attributes"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(16))           # número | entero | sí/no | texto
    unit: Mapped[str] = mapped_column(String(16), default="")
    aliases: Mapped[list] = mapped_column(JSON, default=list)    # etiquetas de ficha técnica
    keywords: Mapped[list] = mapped_column(JSON, default=list)   # palabras en texto libre
    updated_by: Mapped[str] = mapped_column(String(128), default="")


class UnitRow(Base):
    """Unidad que se reconoce en las fuentes y cómo se escribe («lb»: lb, lbs, libras)."""
    __tablename__ = "units"
    unit: Mapped[str] = mapped_column(String(16), primary_key=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    pending: Mapped[list] = mapped_column(JSON, default=list)    # [{alias, example}] reconocidas por la IA, por confirmar
    updated_by: Mapped[str] = mapped_column(String(128), default="")


class UnitConversion(Base):
    """destino = origen × factor. Solo las activas se aplican; las de la IA quedan como propuesta."""
    __tablename__ = "unit_conversions"
    __table_args__ = (UniqueConstraint("from_unit", "to_unit"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_unit: Mapped[str] = mapped_column(String(16))
    to_unit: Mapped[str] = mapped_column(String(16))
    factor: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="activa")     # activa | propuesta
    source: Mapped[str] = mapped_column(String(16), default="manual")     # sistema | manual | ia
    alias: Mapped[str] = mapped_column(String(32), default="")            # cómo venía escrita, si era una unidad nueva
    rationale: Mapped[str] = mapped_column(Text, default="")
    example: Mapped[dict] = mapped_column(JSON, default=dict)             # {product_id, attribute, value, doc, quote}
    occurrences: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    approved_by: Mapped[str] = mapped_column(String(128), default="")


class AppSetting(Base):
    """Ajustes administrables que no son de una regla (p. ej. criterios de nivel de proveedores)."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_by: Mapped[str] = mapped_column(String(128), default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def _migrate(engine) -> None:
    """Agrega columnas nuevas a tablas existentes (create_all solo crea tablas). Sin borrar datos."""
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing:
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = col.type.compile(engine.dialect)
                default = ""
                if col.default is not None and isinstance(col.default.arg, (str, bool, int)):
                    v = col.default.arg
                    default = f" DEFAULT {'TRUE' if v is True else 'FALSE' if v is False else repr(v) if isinstance(v, str) else v}"
                    if engine.dialect.name == "sqlite" and isinstance(v, bool):
                        default = f" DEFAULT {int(v)}"
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl}{default}'))


def database_url() -> str:
    # Sin DATABASE_URL (tests, uso local sin Docker) se usa SQLite en output/.
    from altara import config

    return os.environ.get("DATABASE_URL") or f"sqlite:///{config.path('output') / 'altara.db'}"


_engine = None
_Session = None


def reset() -> None:
    """Olvida el motor actual (tests que cambian DATABASE_URL)."""
    global _engine, _Session
    if _engine is not None:
        _engine.dispose()
    _engine = _Session = None


def session():
    global _engine, _Session
    if _Session is None:
        url = database_url()
        if url.startswith("sqlite"):
            from pathlib import Path

            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, pool_pre_ping=True)
        Base.metadata.create_all(_engine)
        _migrate(_engine)
        _Session = sessionmaker(_engine, expire_on_commit=False)
    return _Session()
