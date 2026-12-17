"""Traducción de errores HTTP de los proveedores a mensajes claros.

Cada proveedor cuenta lo mismo con palabras distintas. Lo importante para
el usuario es distinguir tres casos:

- **Modelo de pago**: la clave funciona, pero el plan gratuito no incluye
  ese modelo. Google AI Studio lo indica con un 429 cuya cuota es
  ``limit: 0``; OpenRouter, con un 402 (sin créditos).
- **Cuota agotada**: el modelo sí es gratuito, pero se superó el límite
  por minuto o por día. Basta con esperar.
- **Clave inválida**.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.providers.base import (
    ProveedorClaveInvalida,
    ProveedorCuotaAgotada,
    ProveedorHTTPError,
    ProveedorModeloDePago,
)

_LIMITE_CERO = re.compile(r"limit\s*[:=]\s*0\b", re.I)
_PAGO = (
    "free tier",
    "free_tier_not",
    "not available on the free tier",
    "only available for paid",
    "requires a paid",
    "paid plan",
    "billing",
    "insufficient credits",
    "insufficient_quota",
    "requires more credits",
    "payment required",
    "upgrade your plan",
)
_CLAVE = ("api key not valid", "invalid api key", "invalid_api_key", "incorrect api key", "api_key_invalid")


def _texto_error(body: str) -> str:
    """Mensaje del proveedor (o el cuerpo crudo) en minúsculas, para buscar."""
    try:
        data: Any = json.loads(body)
    except (TypeError, ValueError):
        return (body or "").lower()
    partes: list[str] = []

    def recorrer(v: Any) -> None:
        if isinstance(v, dict):
            for x in v.values():
                recorrer(x)
        elif isinstance(v, list):
            for x in v:
                recorrer(x)
        elif isinstance(v, (str, int, float)):
            partes.append(str(v))

    recorrer(data)
    return " ".join(partes).lower()


def _nombre(url: str) -> str:
    if "generativelanguage.googleapis.com" in url:
        return "Google AI Studio"
    if "openrouter.ai" in url:
        return "OpenRouter"
    if "groq.com" in url:
        return "Groq"
    return "el proveedor"


def es_modelo_de_pago(status: int, body: str) -> bool:
    texto = _texto_error(body)
    if status == 402:
        return True  # OpenRouter y otros: sin créditos
    if status in (400, 403, 429) and _LIMITE_CERO.search(texto):
        return True  # Google: la cuota gratuita de ese modelo es 0
    if status == 429:
        # El 429 normal de Google también menciona «billing»: solo cuenta la
        # falta de saldo explícita (OpenAI: insufficient_quota).
        return "insufficient_quota" in texto or "insufficient credits" in texto
    return status in (400, 403) and any(p in texto for p in _PAGO)


def _error_http(status: int, body: str, url: str, modelo: str | None = None) -> ProveedorHTTPError:
    """La excepción más precisa para una respuesta HTTP fallida."""
    texto = _texto_error(body)
    proveedor = _nombre(url)
    cual = f"«{modelo}»" if modelo else "elegido"

    if es_modelo_de_pago(status, body):
        return ProveedorModeloDePago(
            status,
            body,
            url,
            f"El modelo {cual} es de pago: tu clave de {proveedor} no tiene cuota "
            "gratuita para él. Elige un modelo gratuito (por ejemplo, uno «flash» "
            "o «flash-lite») o activa la facturación en tu cuenta.",
        )
    if status in (401, 403) or any(p in texto for p in _CLAVE):
        return ProveedorClaveInvalida(
            status,
            body,
            url,
            f"{proveedor[:1].upper()}{proveedor[1:]} rechazó la API Key. Revísala o genera otra.",
        )
    if status == 429:
        return ProveedorCuotaAgotada(
            status,
            body,
            url,
            f"Superaste el límite gratuito de {proveedor} para el modelo {cual} "
            "(peticiones por minuto o por día). Espera un momento y vuelve a intentarlo.",
        )
    if status in (500, 502, 503, 504):
        return ProveedorHTTPError(
            status,
            body,
            url,
            f"{proveedor[:1].upper()}{proveedor[1:]} está saturado ahora mismo "
            f"con el modelo {cual}. Vuelve a intentarlo en un momento o elige otro.",
        )
    if status == 404 and modelo:
        return ProveedorHTTPError(
            status,
            body,
            url,
            f"El modelo {cual} no existe en {proveedor} o tu clave no tiene acceso a él.",
        )
    return ProveedorHTTPError(status, body, url)


def error_http(status: int, body: str, url: str, modelo: str | None = None) -> ProveedorHTTPError:
    """Como _error_http, con el código HTTP al final del mensaje claro."""
    exc = _error_http(status, body, url, modelo)
    if type(exc) is ProveedorHTTPError and str(exc).startswith("HTTP "):
        return exc
    return type(exc)(status, body, url, f"{exc} (HTTP {status})")
