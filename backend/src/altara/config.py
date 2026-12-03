"""Carga de config.yaml y resolución de rutas.

ALTARA_CONFIG apunta al YAML; ALTARA_ROOT es la raíz contra la que se resuelven
las rutas relativas (en Docker, /app; en local, la raíz del repositorio).
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]


def root() -> Path:
    return Path(os.environ.get("ALTARA_ROOT", REPO_ROOT))


@lru_cache(maxsize=1)
def base() -> dict[str, Any]:
    path = Path(os.environ.get("ALTARA_CONFIG", root() / "config.yaml"))
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# Lo que se administra en la interfaz (taxonomía, atributos, palabras clave) se superpone a config.yaml.
_overlay: dict[str, Any] | None = None
_merged: dict[str, Any] | None = None


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def set_overlay(overlay: dict[str, Any] | None) -> None:
    global _overlay, _merged
    _overlay, _merged = overlay, None


def load() -> dict[str, Any]:
    global _merged
    if not _overlay:
        return base()
    if _merged is None:
        _merged = _merge(base(), _overlay)
    return _merged



def path(key: str) -> Path:
    """Ruta absoluta de config['paths'][key]."""
    p = Path(load()["paths"][key])
    return p if p.is_absolute() else root() / p


def input_file(key: str, input_dir: Path | None = None) -> Path:
    """Archivo o carpeta del paquete. Si no tiene el nombre esperado (paquetes cargados desde la
    interfaz), se usa el único .xlsx de la carpeta, o la carpeta misma para fichas y correos."""
    base = input_dir or path("input")
    expected = base / load()["input_files"][key]
    if expected.exists():
        return expected
    if key == "excel":
        found = sorted(base.glob("*.xlsx"))
        return found[0] if len(found) == 1 else expected
    return base
