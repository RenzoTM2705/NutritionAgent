"""Proveedor remoto compatible con la API de OpenAI.

Sirve para OpenAI, OpenRouter, Groq, Together, LM Studio, vLLM y cualquier
servidor que exponga ``POST /chat/completions``.

La clave se recibe ya resuelta (el almacenamiento seguro vive en
``app.security.credentials``); este módulo no la persiste ni la registra.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from typing import Any

import requests

from app.config import OpenAICompatSettings
from app.providers.base import (
    Imagen,
    ModeloIA,
    ProveedorConfigError,
    ProveedorError,
    ProveedorHTTPError,
    ProveedorNoDisponible,
    ProveedorRespuestaError,
    ProveedorTimeout,
    modelo_con_vision,
    modelo_en_la_nube,
    url_en_este_equipo,
)
from app.providers.errores import error_http

logger = logging.getLogger(__name__)


_GEMINI_HOST = "generativelanguage.googleapis.com"

# Segundos de espera antes de cada reintento con 502/503.
_ESPERAS_SATURADO = (1.5, 4.0)


def _contenido(prompt: str, imagenes: Sequence[Imagen]) -> Any:
    if not imagenes:
        return prompt
    return [
        {"type": "text", "text": prompt},
        *({"type": "image_url", "image_url": {"url": i.url}} for i in imagenes),
    ]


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
        self._dormir = time.sleep

    @property
    def model(self) -> str:
        return self._settings.model

    @property
    def api_key_configurada(self) -> bool:
        return bool(self._api_key) or not self._settings.requiere_api_key

    @property
    def es_local(self) -> bool:
        """Si el modelo corre en este equipo (los datos no salen de él)."""
        return url_en_este_equipo(self._base) and not modelo_en_la_nube(self.model)

    @property
    def admite_imagenes(self) -> bool:
        return modelo_con_vision(self.model)

    def with_model(self, nuevo_modelo: str) -> "OpenAICompatibleClient":
        return OpenAICompatibleClient(
            self._settings.model_copy(update={"model": nuevo_modelo}),
            self._api_key,
        )

    # --- transporte ---
    def _url(self, path: str) -> str:
        return f"{self._base}{path}"

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "NutritionAgent/0.3",
        }
        if "openrouter.ai" in self._base:
            # OpenRouter lo usa solo para atribuir el consumo en su panel.
            headers["X-Title"] = "NutritionAgent"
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
        url: str | None = None,
        headers: dict[str, str] | None = None,
        modelo: str | None = None,
    ) -> requests.Response:
        url = url or self._url(path)
        t = timeout if timeout is not None else self._settings.timeout_s
        for intento in range(len(_ESPERAS_SATURADO) + 1):
            try:
                resp = self._session.request(
                    method,
                    url,
                    headers=headers or self._headers(),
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
            # Un proveedor saturado (Google da 503 a menudo) suele responder
            # al poco: se reintenta antes de mostrar el error.
            if resp.status_code not in (502, 503) or intento == len(_ESPERAS_SATURADO):
                break
            self._dormir(_ESPERAS_SATURADO[intento])
        if not resp.ok:
            if modelo is None and isinstance(json_body, dict):
                modelo = json_body.get("model")
            raise error_http(resp.status_code, resp.text, url, modelo)
        return resp

    # --- URL Context (solo Google Gemini) ---
    @property
    def admite_url_context(self) -> bool:
        """Si el proveedor puede leer páginas web enteras (Google Gemini)."""
        return _GEMINI_HOST in self._base and bool(self._api_key)

    def leer_urls(
        self, prompt: str, *, timeout: float | None = None, max_tokens: int = 4096
    ) -> tuple[str, dict[str, str]]:
        """Genera con la herramienta URL Context de Gemini.

        El modelo abre las URL que aparecen en ``prompt`` y lee las páginas
        completas, no solo los fragmentos del buscador. Usa la API nativa de
        Gemini (la compatible con OpenAI no expone la herramienta).
        Devuelve el texto y el estado de lectura de cada URL.
        """
        if not self.admite_url_context:
            raise ProveedorConfigError("URL Context solo está disponible con Google Gemini.")
        modelo = (self._settings.model or "").removeprefix("models/")
        raiz = self._base.removesuffix("/openai")
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"url_context": {}}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens},
        }
        resp = self._request(
            "POST",
            "",
            url=f"{raiz}/models/{modelo}:generateContent",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "NutritionAgent/0.3",
                "x-goog-api-key": self._api_key,
            },
            json_body=body,
            timeout=timeout,
            modelo=modelo,
        )
        try:
            datos = resp.json()
            candidato = (datos.get("candidates") or [{}])[0]
            partes = (candidato.get("content") or {}).get("parts") or []
        except (ValueError, AttributeError, IndexError) as exc:
            raise ProveedorRespuestaError("Gemini devolvió una respuesta ilegible.") from exc
        texto = "".join(p.get("text", "") for p in partes if isinstance(p, dict) and not p.get("thought"))
        meta = candidato.get("urlContextMetadata") or candidato.get("url_context_metadata") or {}
        estados = {
            str(m.get("retrievedUrl") or m.get("retrieved_url") or ""): str(
                m.get("urlRetrievalStatus") or m.get("url_retrieval_status") or ""
            )
            for m in (meta.get("urlMetadata") or meta.get("url_metadata") or [])
            if isinstance(m, dict)
        }
        if not texto.strip():
            raise ProveedorRespuestaError("Gemini no devolvió texto al leer las páginas.")
        return texto, estados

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
        imagenes: Sequence[Imagen] = (),
    ) -> str:
        opts = options or {}
        temperature = float(opts.get("temperature", self._settings.temperature))
        max_tokens = int(
            opts.get("num_predict", opts.get("max_tokens", self._settings.max_tokens))
        )
        body: dict[str, Any] = {
            "model": model or self._settings.model,
            "messages": [{"role": "user", "content": _contenido(prompt, imagenes)}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if format_json:
            body["response_format"] = {"type": "json_object"}

        try:
            resp = self._request(
                "POST", "/chat/completions", json_body=body, timeout=timeout
            )
        except ProveedorHTTPError as exc:
            # Algunos servidores compatibles no admiten response_format.
            no_soporta_json = (
                format_json
                and exc.status_code in (400, 422)
                and "response_format" in exc.body.lower()
            )
            if not no_soporta_json:
                raise
            body.pop("response_format", None)
            resp = self._request(
                "POST", "/chat/completions", json_body=body, timeout=timeout
            )

        data = self._cuerpo_json(resp)
        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            detalle = data.get("error") if isinstance(data, dict) else None
            if isinstance(detalle, dict):
                detalle = detalle.get("message") or detalle
            if detalle:
                raise ProveedorRespuestaError(
                    f"El proveedor devolvió un error: {detalle}"
                )
            raise ProveedorRespuestaError("La respuesta no contiene 'choices'.")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict):
            raise ProveedorRespuestaError(
                "La respuesta no contiene 'choices[0].message'."
            )
        texto = self._texto_de_mensaje(message)
        if not texto.strip():
            raise ProveedorRespuestaError(
                "El proveedor devolvió una respuesta vacía. Si usas un modelo "
                "de razonamiento, sube el límite de tokens o elige otro modelo."
            )
        return texto

    # --- lectura de respuestas ---
    @staticmethod
    def _texto_de_mensaje(message: dict[str, Any]) -> str:
        """Extrae el texto aunque el proveedor use formatos alternativos."""
        contenido = message.get("content")
        if isinstance(contenido, str) and contenido.strip():
            return contenido
        if isinstance(contenido, list):
            trozos: list[str] = []
            for parte in contenido:
                if isinstance(parte, dict):
                    texto = parte.get("text")
                    if isinstance(texto, str):
                        trozos.append(texto)
                elif isinstance(parte, str):
                    trozos.append(parte)
            unido = "".join(trozos)
            if unido.strip():
                return unido
        # Modelos de razonamiento: algunos exponen la respuesta en 'reasoning'.
        for clave in ("reasoning", "reasoning_content"):
            razonamiento = message.get(clave)
            if isinstance(razonamiento, str) and razonamiento.strip():
                return razonamiento
        return contenido if isinstance(contenido, str) else ""

    @classmethod
    def _cuerpo_json(cls, resp: requests.Response) -> dict[str, Any]:
        """Convierte la respuesta a JSON, tolerando servidores con SSE."""
        try:
            data = resp.json()
        except (json.JSONDecodeError, ValueError):
            data = None
        if isinstance(data, dict):
            return data

        texto = (resp.text or "").strip()
        desde_sse = cls._desde_sse(texto)
        if desde_sse is not None:
            return desde_sse

        headers = getattr(resp, "headers", None)
        tipo = headers.get("Content-Type", "") if hasattr(headers, "get") else ""
        if not isinstance(tipo, str):
            tipo = ""
        status = getattr(resp, "status_code", "?")
        raise ProveedorRespuestaError(
            "El proveedor devolvió una respuesta que no es JSON "
            f"(HTTP {status}, tipo {tipo or 'desconocido'}). "
            f"Inicio de la respuesta: {texto[:180]!r}"
        )

    @staticmethod
    def _desde_sse(texto: str) -> dict[str, Any] | None:
        """Reconstruye una respuesta enviada como text/event-stream."""
        if "data:" not in texto:
            return None
        partes: list[str] = []
        ultimo: dict[str, Any] | None = None
        for linea in texto.splitlines():
            if not linea.startswith("data:"):
                continue
            dato = linea[len("data:") :].strip()
            if not dato or dato == "[DONE]":
                continue
            try:
                evento = json.loads(dato)
            except json.JSONDecodeError:
                continue
            if not isinstance(evento, dict):
                continue
            ultimo = evento
            choices = evento.get("choices")
            if not isinstance(choices, list) or not choices:
                continue
            delta = choices[0].get("delta") if isinstance(choices[0], dict) else None
            if not isinstance(delta, dict):
                continue
            trozo = delta.get("content")
            if isinstance(trozo, str):
                partes.append(trozo)
        if partes:
            return {"choices": [{"message": {"content": "".join(partes)}}]}
        return ultimo


    def check_model(self, name: str, *, timeout_s: float = 60.0) -> None:
        text = self.generate(
            "Responde solo con la palabra: ok",
            model=name,
            # Margen para los modelos que razonan antes de responder: con
            # pocos tokens los gastan pensando y la respuesta llega vacía.
            options={"temperature": 0.0, "num_predict": 512},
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
