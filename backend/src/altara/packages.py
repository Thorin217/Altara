"""Cargas de paquetes desde la interfaz.

Acepta el Excel de alta, las fichas en PDF y las aclaraciones en .txt, sueltos o en
un .zip. Los guarda en output/packages/<id>/ con la estructura que espera la
ingesta y los lee una vez para validar el paquete antes de registrarlo.
"""
from __future__ import annotations

import io
import shutil
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import time

from altara import config
from altara.ingest import NeedsMapping, Package, excel_reader, load_package

MAX_FILE = 20 * 1024 * 1024      # 20 MB por archivo
MAX_TOTAL = 60 * 1024 * 1024     # 60 MB por paquete
MAX_FILES = 200
KINDS = {".xlsx": "Alta del proveedor", ".pdf": "Ficha técnica", ".txt": "Aclaración del proveedor",
         ".eml": "Aclaración del proveedor"}


class PackageError(ValueError):
    pass


class PackageNeedsMapping(Exception):
    """El Excel trae columnas que no se reconocen: el paquete queda pendiente hasta asociarlas."""

    def __init__(self, token: str, need: NeedsMapping):
        super().__init__(str(need))
        self.token, self.need = token, need


PENDING_TTL = 24 * 3600


def _pending_dir() -> Path:
    return config.path("output") / "packages" / "pendientes"


def _clean_pending() -> None:
    root = _pending_dir()
    if root.exists():
        for d in root.iterdir():
            if d.is_dir() and time.time() - d.stat().st_mtime > PENDING_TTL:
                shutil.rmtree(d, ignore_errors=True)


def open_package(folder: Path, layout=None) -> Package:
    """Lee un paquete con los formatos de Excel guardados y la taxonomía maestra vigente."""
    from altara.db import store
    return load_package(folder, layout=layout, mappings=store.column_mappings(), taxonomy=store.master_taxonomy())


def confirm_mapping(token: str, mapping: dict[str, str], user: str) -> tuple[Path, Package]:
    """Aplica el mapeo confirmado, lo guarda para el próximo Excel igual y registra el paquete."""
    from altara.db import store
    if not token.isalnum():
        raise PackageError("Carga no válida.")
    pending = _pending_dir() / token
    if not pending.exists():
        raise PackageError("La carga venció o ya se confirmó. Vuelve a subir los archivos.")
    xlsx = config.input_file("excel", pending)
    try:
        need_sheet, need_row = _pending_layout(pending)
        layout = excel_reader.layout_from_mapping(xlsx, need_sheet, need_row, mapping)
        pkg = open_package(pending, layout=layout)
    except ValueError as e:
        raise PackageError(str(e))
    if not pkg.products:
        raise PackageError("Con esas columnas no queda ningún producto completo.")
    store.save_column_mapping(layout.signature, layout.sheet,
                              {k: layout.headers[i] for k, i in layout.columns.items()}, layout.headers, user)
    folder = config.path("output") / "packages" / token
    shutil.move(str(pending), str(folder))
    return folder, open_package(folder)


def _pending_layout(folder: Path) -> tuple[str, int]:
    meta = (folder / ".mapeo").read_text(encoding="utf-8").split("\n")
    return meta[0], int(meta[1])


@dataclass
class Incoming:
    name: str
    data: bytes


def _safe_name(name: str) -> str:
    base = PurePosixPath(name.replace("\\", "/")).name
    if not base or base.startswith("."):
        return ""
    return base


def _expand(files: list[Incoming]) -> list[Incoming]:
    """Abre los .zip (sin respetar carpetas: solo los nombres de archivo)."""
    out: list[Incoming] = []
    for f in files:
        if f.name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(f.data)) as z:
                    for info in z.infolist():
                        if info.is_dir() or info.file_size > MAX_FILE:
                            continue
                        name = _safe_name(info.filename)
                        if name and not info.filename.startswith("__MACOSX"):
                            out.append(Incoming(name, z.read(info)))
            except zipfile.BadZipFile:
                raise PackageError(f"{f.name} no es un .zip válido.")
        else:
            out.append(f)
    return out


def describe_files(pkg: Package, folder: Path) -> list[dict]:
    covered: dict[str, set[str]] = {}
    dates: dict[str, str | None] = {}
    excel = config.input_file("excel", folder).name
    for p in pkg.products:
        for fr in p.fragments:
            name = excel if "!" in fr.doc_id else fr.doc_id
            covered.setdefault(name, set()).add(p.base.product_id)
            dates.setdefault(name, fr.doc_date)
    out = []
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix.lower() in KINDS:
            out.append({"name": path.name, "kind": KINDS[path.suffix.lower()], "size": path.stat().st_size,
                        "date": dates.get(path.name), "products": sorted(covered.get(path.name, []))})
    return out


ADDABLE = {".pdf", ".txt", ".eml"}


def add_files(folder: Path, files: list[Incoming]) -> tuple[list[str], set[str], Package]:
    """Fichas o correos que llegaron después de la carga: se guardan en el paquete, se vuelve a leer y se
    informa qué productos tocan (por SKU, modelo o nombre de archivo). Si ninguno se asocia, no se guarda nada."""
    files = [f for f in _expand(files) if _safe_name(f.name)]
    if not files:
        raise PackageError("No llegaron archivos.")
    if any(f.name.lower().endswith(".xlsx") for f in files):
        raise PackageError("Aquí se agregan fichas y correos. Un Excel nuevo es un paquete nuevo: usa «Cargar paquete».")
    unknown = sorted({f.name for f in files if Path(f.name).suffix.lower() not in ADDABLE})
    if unknown:
        raise PackageError(f"Formato no admitido: {', '.join(unknown[:3])}. Se aceptan .pdf, .txt, .eml o un .zip.")
    if any(len(f.data) > MAX_FILE for f in files):
        raise PackageError("Cada archivo puede pesar hasta 20 MB.")
    cfg = config.load()["input_files"]
    written: list[Path] = []
    for f in files:
        name = _safe_name(f.name)
        ext = Path(name).suffix.lower()
        target_dir = folder / (cfg["pdf_dir"] if ext == ".pdf" else cfg["email_dir"])
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / name
        if target.exists() and target.read_bytes() == f.data:
            continue                         # ya estaba: no es un documento nuevo
        n = 2
        while target.exists():               # versión nueva con el mismo nombre: no se pisa la anterior
            target = target_dir / f"{Path(name).stem}_v{n}{ext}"
            n += 1
        target.write_bytes(f.data)
        written.append(target)
    if not written:
        raise PackageError("Esos archivos ya estaban en el paquete.")
    names = {p.name for p in written}

    def rollback():
        for p in written:
            p.unlink(missing_ok=True)

    try:
        pkg = open_package(folder)
    except Exception as e:
        rollback()
        raise PackageError(f"No se pudo leer el paquete con los archivos nuevos: {e}")
    affected = {p.base.product_id for p in pkg.products if any(fr.doc_id in names for fr in p.fragments)}
    if not affected:
        notes = [w for w in pkg.warnings if any(n in w for n in names)]
        rollback()
        raise PackageError("Ningún archivo se pudo asociar a un producto del paquete"
                           + (f": {' · '.join(notes)}" if notes else ". Revisa que nombren el SKU o el modelo."))
    return sorted(names), affected, pkg


def save_upload(files: list[Incoming]) -> tuple[Path, Package]:
    files = _expand(files)
    files = [f for f in files if _safe_name(f.name)]
    if not files:
        raise PackageError("No llegaron archivos.")
    if len(files) > MAX_FILES:
        raise PackageError(f"Máximo {MAX_FILES} archivos por paquete.")
    if sum(len(f.data) for f in files) > MAX_TOTAL:
        raise PackageError("El paquete supera los 60 MB.")
    unknown = sorted({f.name for f in files if Path(f.name).suffix.lower() not in KINDS})
    if unknown:
        raise PackageError(f"Formato no admitido: {', '.join(unknown[:3])}. Se aceptan .xlsx, .pdf, .txt, .eml o un .zip.")
    excels = [f for f in files if f.name.lower().endswith(".xlsx")]
    if len(excels) != 1:
        raise PackageError("El paquete debe traer un solo Excel de alta (.xlsx)." if excels
                           else "Falta el Excel de alta de productos (.xlsx).")
    if any(len(f.data) > MAX_FILE for f in files):
        raise PackageError("Cada archivo puede pesar hasta 20 MB.")

    cfg = config.load()["input_files"]
    _clean_pending()
    token = uuid.uuid4().hex[:12]
    folder = config.path("output") / "packages" / token
    (folder / cfg["pdf_dir"]).mkdir(parents=True)
    (folder / cfg["email_dir"]).mkdir()
    for f in files:
        name = _safe_name(f.name)
        ext = Path(name).suffix.lower()
        target = folder / (cfg["pdf_dir"] if ext == ".pdf" else cfg["email_dir"] if ext in (".txt", ".eml") else "") / name
        target.write_bytes(f.data)
    try:
        pkg = open_package(folder)
    except NeedsMapping as need:
        pending = _pending_dir() / token
        pending.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(folder), str(pending))
        (pending / ".mapeo").write_text(f"{need.sheet}\n{need.header_row}", encoding="utf-8")
        raise PackageNeedsMapping(token, need)
    except Exception as e:
        shutil.rmtree(folder, ignore_errors=True)
        raise PackageError(f"No se pudo leer el paquete: {e}")
    if not pkg.products:
        shutil.rmtree(folder, ignore_errors=True)
        raise PackageError("El Excel no trae productos en la hoja de alta.")
    return folder, pkg
