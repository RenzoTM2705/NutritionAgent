"""Proveedor remoto compatible con la API de OpenAI.

Sirve para OpenAI, OpenRouter, Groq, Together, LM Studio, vLLM y cualquier
servidor que exponga ``POST /chat/completions``.

La clave se recibe ya resuelta (el almacenamiento seguro vive en
``app.security.credentials``); este módulo no la persiste ni la registra.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import requests

from app.config import OpenAICompatSettings
from app.providers.base import (
    ModeloIA,
    ProveedorConfigError,
    ProveedorError,
    ProveedorHTTPError,
    ProveedorNoDisponible,
    ProveedorRespuestaError,
    ProveedorTimeout,
)

logger = logging.getLogger(__name__)


class OpenAICompatibleClient:
    """Cliente mínimo para APIs con formato OpenAI."""

    def __init__(
        self,
        settings: OpenAICompatSettings,
        api_key: str | None = None,
        *,
        session: requests.Session | None = None,
    ) -> None:
        self._settings = settings
        self._api_key = (api_key or "").strip()
        self._session = session or requests.Session()
        self._base = settings.base_url.rstrip("/")

    @property
    def model(self) -> str:
        return self._settings.model

    @property
    def api_key_configurada(self) -> bool:
        return bool(self._api_key) or not self._settings.requiere_api_key

    def with_model(self, nuevo_modelo: str) -> "OpenAICompatibleClient":
        return OpenAICompatibleClient(
            self._settings.model_copy(update={"model": nuevo_modelo}),
            self._api_key,
        )

    # --- transporte ---
    def _url(self, path: str) -> str:
        return f"{self._base}{path}"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        elif self._settings.requiere_api_key:
            raise ProveedorConfigError(
                "Falta la API Key del proveedor remoto. Configúrala en Ajustes."
            )
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> requests.Response:
        url = self._url(path)
        t = timeout if timeout is not None else self._settings.timeout_s
        try:
            resp = self._session.request(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                timeout=t,
            )
        except requests.exceptions.Timeout as exc:
            raise ProveedorTimeout(
                f"Timeout ({t}s) contactando {url}."
            ) from exc
        except requests.exceptions.ConnectionError as exc:
            raise ProveedorNoDisponible(
                f"No se puede conectar con {self._base}. Revisa la URL y la red."
            ) from exc
        if not resp.ok:
            raise ProveedorHTTPError(resp.status_code, resp.text, url)
        return resp

    # --- API pública ---
    def ping(self) -> bool:
        """Comprueba que el servicio responde.

        Si falta la API Key se propaga ``ProveedorConfigError`` para que la
        interfaz explique exactamente qué configurar, en vez de mostrar un
        genérico "no responde".
        """
        try:
            self._request("GET", "/models", timeout=8.0)
            return True
        except ProveedorConfigError:
            raise
        except ProveedorError:
            return False

    def list_models(self) -> list[ModeloIA]:
        resp = self._request("GET", "/models")
        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise ProveedorRespuestaError("La lista de modelos no es JSON.") from exc
        raw = data.get("data") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            raise ProveedorRespuestaError("La respuesta no contiene 'data' como lista.")
        out: list[ModeloIA] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id:
                continue
            out.append(
                ModeloIA(
                    id=model_id,
                    nombre=str(item.get("name") or model_id),
                    detalle=str(item.get("owned_by") or ""),
                )
            )
        return sorted(out, key=lambda m: m.id)

    def has_model(self, name: str) -> bool:
        try:
            return any(m.id == name for m in self.list_models())
        except (ProveedorNoDisponible, ProveedorHTTPError, ProveedorRespuestaError):
            return False

    def generate(
        self,
        prompt: str,
        *,
        model: str | None = None,
        format_json: bool = False,
        options: dict[str, Any] | None = None,
        keep_alive: str | None = None,  # aceptado por compatibilidad; no aplica
        timeout: float | None = None,
    ) -> str:
        opts = options or {}
        temperature = float(opts.get("temperature", self._settings.temperature))
        max_tokens = int(
            opts.get("num_predict", opts.get("max_tokens", self._settings.max_tokens))
        )
        body: dict[str, Any] = {
            "model": model or self._settings.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if format_json:
            body["response_format"] = {"type": "json_object"}

        resp = self._request(
            "POST", "/chat/completions", json_body=body, timeout=timeout
        )
        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise ProveedorRespuestaError("La respuesta no es JSON.") from exc
        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise ProveedorRespuestaError("La respuesta no contiene 'choices'.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise ProveedorRespuestaError(
                "La respuesta no contiene 'choices[0].message.content'."
            )
        return content

    def check_model(self, name: str, *, timeout_s: float = 60.0) -> None:
        text = self.generate(
            "Responde solo con la palabra: ok",
            model=name,
            options={"temperature": 0.0, "num_predict": 8},
            timeout=timeout_s,
        )
        if not text.strip():
            raise ProveedorRespuestaError(
                f"El modelo '{name}' devolvió una respuesta vacía."
            )

    def test_structured_output(
        self, name: str, *, timeout_s: float = 60.0
    ) -> dict[str, Any]:
        prompt = (
            "Devuelve SOLO un objeto JSON con las claves "
            "'alimento' (string), 'gramos' (number) y 'calorias' (number) "
            "para: 150 gramos de arroz blanco cocido."
        )
        raw = self.generate(
            prompt,
            model=name,
            format_json=True,
            options={"temperature": 0.0, "num_predict": 128},
            timeout=timeout_s,
        )
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProveedorRespuestaError(
                f"El modelo '{name}' no devolvió JSON válido: {raw[:200]!r}"
            ) from exc
        if not isinstance(parsed, dict):
            raise ProveedorRespuestaError(
                f"El modelo '{name}' devolvió JSON que no es objeto."
            )
        for key in ("alimento", "gramos", "calorias"):
            if key not in parsed:
                raise ProveedorRespuestaError(
                    f"El modelo '{name}' devolvió JSON sin la clave '{key}'."
                )
        return parsed

    def close(self) -> None:
        self._session.close()
