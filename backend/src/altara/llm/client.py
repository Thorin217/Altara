"""Adaptador LLM: un solo punto de contacto con el proveedor.

- Proveedor configurable (gemini | openai | claude_vertex | none) en config.yaml.
- Temperatura 0 y salida estructurada con un modelo Pydantic (esquema cerrado).
- Caché en disco por hash(proveedor + modelo + sistema + prompt + esquema): repetir
  una corrida no gasta tokens y da el mismo resultado.
- Cada llamada real se registra en output/cost_log.csv (producto, paso, tokens, costo, latencia).
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Type, TypeVar

from pydantic import BaseModel

from altara import config

T = TypeVar("T", bound=BaseModel)

COST_LOG_FIELDS = ["ts", "product_id", "step", "provider", "model", "input_tokens",
                   "output_tokens", "cost_usd", "latency_ms", "cached"]


class LLMUnavailable(RuntimeError):
    """No hay proveedor configurado o falta la credencial: el pipeline usa el modo sin LLM."""


@dataclass
class LLMResult:
    data: BaseModel
    input_tokens: int
    output_tokens: int
    cost_usd: float
    model: str
    latency_ms: int
    cached: bool


class LLMClient:
    def __init__(self, provider: str | None = None):
        cfg = config.load()["llm"]
        self.cfg = cfg
        # ALTARA_LLM_PROVIDER (en .env) elige el proveedor sin tocar config.yaml: gemini | openai | none
        self.provider = provider or os.environ.get("ALTARA_LLM_PROVIDER") or cfg["provider"]
        self.cache_dir = config.path("cache")
        self.cost_log = config.path("output") / "cost_log.csv"
        self._sdk = None
        self._last_call: dict[str, float] = {}   # modelo → instante de la última llamada real

    # -- disponibilidad -----------------------------------------------------
    @property
    def enabled(self) -> bool:
        if self.provider == "none":
            return False
        if self.provider == "gemini":
            return bool(self.cfg.get("vertex") or os.environ.get("GEMINI_API_KEY"))
        if self.provider == "openai":
            return bool(os.environ.get("OPENAI_API_KEY"))
        return False  # claude_vertex: pendiente de implementar en el adaptador

    def _models(self) -> dict:
        return self.cfg.get("openai_models", {}) if self.provider == "openai" else self.cfg["models"]

    def model_for(self, step: str) -> str:
        return self._models()[step]

    # -- llamada principal --------------------------------------------------
    def generate(self, *, step: str, product_id: str, system: str, prompt: str,
                 schema: Type[T], model: str | None = None) -> LLMResult:
        if not self.enabled:
            raise LLMUnavailable(f"proveedor '{self.provider}' sin credenciales")
        model = model or self.model_for(step)
        key = self._cache_key(model, system, prompt, schema)
        cached = self._cache_get(key)
        if cached is not None:
            result = LLMResult(data=schema.model_validate(cached["data"]), input_tokens=cached["input_tokens"],
                               output_tokens=cached["output_tokens"], cost_usd=cached["cost_usd"],
                               model=model, latency_ms=0, cached=True)
        else:
            t0 = time.perf_counter()
            data, tin, tout, used = self._call_with_retries(model, system, prompt, schema)
            latency = int((time.perf_counter() - t0) * 1000)
            result = LLMResult(data=data, input_tokens=tin, output_tokens=tout,
                               cost_usd=self._cost(used, tin, tout), model=used,
                               latency_ms=latency, cached=False)
            self._cache_put(key, result)
        self._log(product_id, step, result)
        return result

    # -- reintentos y respaldo ---------------------------------------------
    RETRYABLE = ("429", "500", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE")

    def _call_with_retries(self, model, system, prompt, schema):
        """Reintenta con espera exponencial ante saturación/cuota; luego prueba el modelo de respaldo.
        Devuelve (data, tokens_entrada, tokens_salida, modelo_usado)."""
        candidates = [model]
        fallback = self._models().get("fallback")
        if fallback and fallback != model:
            candidates.append(fallback)
        last: Exception | None = None
        for m in candidates:
            for attempt in range(self.cfg.get("max_retries", 3) + 1):
                try:
                    self._throttle(m)
                    call = self._call_openai if self.provider == "openai" else self._call_gemini
                    data, tin, tout = call(m, system, prompt, schema)
                    return data, tin, tout, m
                except Exception as exc:  # el SDK expone varios tipos; se decide por el mensaje
                    last = exc
                    if not any(code in str(exc) for code in self.RETRYABLE):
                        break  # error no transitorio (esquema, 404, credencial): no insistir con este modelo
                    time.sleep(min(2 ** attempt, 20))
        raise RuntimeError(f"LLM sin respuesta tras reintentos y respaldo: {last}") from last

    _lock = threading.Lock()          # compartido: varios productos se procesan en paralelo

    def _rpm(self, model: str) -> float | None:
        """Llamadas por minuto permitidas. GEMINI_RPM (en .env) reemplaza el valor de config.yaml para el
        modelo principal: 15 en la capa gratuita; con facturación activa se puede subir (p. ej. 1000)."""
        env = os.environ.get("LLM_RPM") or (os.environ.get("GEMINI_RPM") if self.provider == "gemini" else None)
        if env and model == self.model_for("extraction"):
            return float(env) or None
        return (self.cfg.get("rate_limits", {}).get(model) or {}).get("rpm")

    def _throttle(self, model: str) -> None:
        """Espacia las llamadas según el RPM (15 RPM → una cada 4 s), también entre hilos: cada hilo reserva
        su turno bajo el candado y espera fuera de él."""
        rpm = self._rpm(model)
        if not rpm:
            return
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._last_call.get(model, 0.0) + 60.0 / rpm)
            self._last_call[model] = turn
        if turn > now:
            time.sleep(turn - now)

    # -- proveedores --------------------------------------------------------
    def _gemini(self):
        with self._lock:
            return self._gemini_locked()

    def _gemini_locked(self):
        if self._sdk is None:
            from google import genai  # import diferido: el modo sin LLM no lo necesita

            if self.cfg.get("vertex"):
                self._sdk = genai.Client(vertexai=True, project=self.cfg.get("vertex_project"),
                                         location=self.cfg.get("vertex_location"))
            else:
                self._sdk = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        return self._sdk

    def _openai(self):
        with self._lock:
            if self._sdk is None:
                from openai import OpenAI   # import diferido
                self._sdk = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=self.cfg.get("timeout_s", 60))
            return self._sdk

    def _call_openai(self, model, system, prompt, schema):
        """Salida estructurada de OpenAI: la respuesta se valida contra el mismo esquema Pydantic que con Gemini."""
        resp = self._openai().chat.completions.parse(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            response_format=schema,
            temperature=self.cfg.get("temperature", 0),
        )
        msg = resp.choices[0].message
        if msg.parsed is None:
            raise RuntimeError(f"OpenAI no devolvió el formato pedido: {msg.refusal or 'respuesta vacía'}")
        usage = resp.usage
        return msg.parsed, int(usage.prompt_tokens or 0), int(usage.completion_tokens or 0)

    def _call_gemini(self, model, system, prompt, schema):
        from google.genai import types

        resp = self._gemini().models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=self.cfg.get("temperature", 0),
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        data = resp.parsed if isinstance(resp.parsed, schema) else schema.model_validate_json(resp.text)
        usage = resp.usage_metadata
        # Los tokens de razonamiento ("thinking") se facturan como salida.
        out = int(usage.candidates_token_count or 0) + int(getattr(usage, "thoughts_token_count", 0) or 0)
        return data, int(usage.prompt_token_count or 0), out

    # -- costo, caché y log -------------------------------------------------
    def _cost(self, model: str, tin: int, tout: int) -> float:
        price = self.cfg.get("pricing_per_million", {}).get(model)
        if not price:
            return -1.0  # precio desconocido: se reporta explícitamente, nunca como gratis
        return round(tin / 1e6 * price["input"] + tout / 1e6 * price["output"], 6)

    def _cache_key(self, model, system, prompt, schema) -> str:
        payload = json.dumps([self.provider, model, system, prompt, schema.model_json_schema()],
                             ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _cache_get(self, key: str):
        f = self.cache_dir / f"{key}.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def _cache_put(self, key: str, r: LLMResult) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{key}.json").write_text(json.dumps({
            "data": r.data.model_dump(mode="json"), "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens, "cost_usd": r.cost_usd,
        }, ensure_ascii=False), encoding="utf-8")

    def _log(self, product_id: str, step: str, r: LLMResult) -> None:
        with self._lock:
            self._log_locked(product_id, step, r)

    def _log_locked(self, product_id: str, step: str, r: LLMResult) -> None:
        self.cost_log.parent.mkdir(parents=True, exist_ok=True)
        new = not self.cost_log.exists()
        with self.cost_log.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=COST_LOG_FIELDS)
            if new:
                w.writeheader()
            w.writerow({
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "product_id": product_id, "step": step, "provider": self.provider, "model": r.model,
                "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                # una respuesta en caché no cuesta nada en esta corrida
                "cost_usd": 0.0 if r.cached else r.cost_usd,
                "latency_ms": r.latency_ms, "cached": r.cached,
            })
