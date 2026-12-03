"""Ejecución del pipeline como trabajo: en segundo plano (interfaz) o en primer plano (CLI).

Un solo procesamiento a la vez: el modelo tiene límite de llamadas por minuto y los
resultados de una corrida se comparan con la anterior, así que no conviene mezclarlas.
"""
from __future__ import annotations

import threading
import traceback
from pathlib import Path

from altara import config
from altara.db import store
from altara.evaluate import evaluate, load_expected, report
from altara.ingest import Package, load_package
from altara.llm.client import LLMClient, LLMUnavailable
from altara.pipeline import RunOutput, process_package, write_outputs

_lock = threading.Lock()


class Busy(RuntimeError):
    pass


def _evaluate(out: RunOutput, output_dir: Path) -> None:
    """Solo si los productos son los del caso de referencia (hay resultado esperado)."""
    try:
        expected = load_expected()
    except FileNotFoundError:
        return
    if not out.records or any(r.product_id not in expected for r in out.records):
        return
    ev = evaluate(out.records, expected)
    out.summary["evaluation"] = ev
    (output_dir / "eval_report.md").write_text(report(ev, out.summary), encoding="utf-8")


def _execute(run_id: int, pkg: Package, use_llm: bool, only: str | None, output_dir: Path,
             carry: tuple[int, set[str]] | None = None) -> RunOutput:
    store.apply_taxonomy()
    ruleset = store.ruleset()
    store.set_progress(run_id, 0, len(pkg.products), "", state="running")
    out = process_package(pkg, use_llm=use_llm, ruleset=ruleset, only=only,
                          progress=lambda d, t, cur: store.set_progress(run_id, d, t, cur))
    out.summary["rules"] = ruleset.snapshot()
    out.summary["unit_proposals"] = _unit_findings(out, use_llm)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_outputs(out, output_dir)
    _evaluate(out, output_dir)
    store.save_records(run_id, out.records)
    if carry:
        out.summary["decisions_kept"] = store.carry_decisions(carry[0], run_id, carry[1])
    store.finish_run(run_id, out.summary)
    return out


def _unit_findings(out: RunOutput, use_llm: bool) -> int:
    """Guarda las formas de escribir que reconoció la IA y propone factores para lo que no se pudo convertir."""
    if not out.unit_gaps and not out.unit_aliases:
        return 0
    proposer = None
    if use_llm:
        from altara.rules import unit_ai
        llm = LLMClient()

        def proposer(gap: dict):
            try:
                return unit_ai.propose_factor(gap, llm)[0]
            except Exception:
                return None
    return store.record_unit_findings(out.unit_gaps, out.unit_aliases, proposer)


def _mode_model(use_llm: bool) -> tuple[str, str]:
    if not use_llm:
        return "no-llm", "none"
    llm = LLMClient()
    if not llm.enabled:
        raise LLMUnavailable("No hay credenciales de IA configuradas (GEMINI_API_KEY u OPENAI_API_KEY).")
    return "llm", llm.model_for("extraction")


def run_now(*, input_dir: str | None, use_llm: bool, only: str | None, output_dir: Path, save: bool = True) -> RunOutput:
    """CLI: procesa en primer plano. Con save=False no toca la base de datos."""
    pkg = load_package(Path(input_dir) if input_dir else None)
    if not save:
        out = process_package(pkg, use_llm=use_llm, only=only)
        write_outputs(out, output_dir)
        _evaluate(out, output_dir)
        return out
    mode, model = _mode_model(use_llm)
    store.ensure_taxonomy()
    store.ensure_units()
    store.apply_taxonomy()
    if store.master_taxonomy():
        pkg = load_package(Path(input_dir) if input_dir else None, taxonomy=store.master_taxonomy())
    package_row = store.ensure_sample_package() if not input_dir else None
    store.ensure_rules(pkg.rules)
    run_id = store.create_run(mode, model, package_row.id if package_row else None, "línea de comandos")
    try:
        return _execute(run_id, pkg, use_llm, only, output_dir)
    except Exception as e:
        store.finish_run(run_id, {}, state="failed", error=str(e))
        raise


def start(package_id: int, use_llm: bool, user: str, carry: tuple[int, set[str]] | None = None) -> int:
    """Interfaz: crea la corrida y la procesa en un hilo. Devuelve el id de la corrida."""
    busy = Busy("Ya hay un procesamiento en curso. Espera a que termine.")
    if not _lock.acquire(blocking=False):
        raise busy
    if store.active_run() is not None:
        _lock.release()
        raise busy
    try:
        row = store.get_package(package_id)
        if row is None:
            raise KeyError(package_id)
        mode, model = _mode_model(use_llm)
        from altara.packages import open_package
        pkg = open_package(Path(row.path))
        store.ensure_rules(pkg.rules)
        run_id = store.create_run(mode, model, package_id, user, total=len(pkg.products))
    except Exception:
        _lock.release()
        raise

    def work():
        try:
            _execute(run_id, pkg, use_llm, None, config.path("output"), carry)
        except Exception as e:  # el error queda en la corrida para mostrarlo en la interfaz
            traceback.print_exc()
            store.finish_run(run_id, {}, state="failed", error=friendly_error(e))
        finally:
            _lock.release()

    threading.Thread(target=work, name=f"run-{run_id}", daemon=True).start()
    return run_id


def friendly_error(e: Exception) -> str:
    text = str(e)
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "Se alcanzó el límite de uso del modelo de IA. Intenta más tarde o procesa sin IA."
    if "503" in text or "UNAVAILABLE" in text:
        return "El modelo de IA no está disponible en este momento. Intenta de nuevo en unos minutos."
    if isinstance(e, LLMUnavailable):
        return "La IA no está configurada en este servidor. Procesa sin IA o pide al administrador que la active."
    return f"No se pudo procesar el paquete: {text}"
