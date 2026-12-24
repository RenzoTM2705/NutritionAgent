"""Contrato común para proveedores de IA.

La aplicación debe poder hablar con un modelo local (Ollama) o con un
servicio remoto compatible con OpenAI sin cambiar el agente. Todo lo que
el agente necesita es un objeto que cumpla ``ProveedorIA``.

Reglas:
- El proveedor solo traduce texto a texto. No conoce nutrición.
- Los errores se normalizan para que la UI muestre un mensaje claro.
- Las credenciales nunca forman parte de esta capa.
"""

from __future__ import annotations

import base64
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlparse


class ProveedorError(Exception):
    """Base para errores de cualquier proveedor de IA."""


class ProveedorNoDisponible(ProveedorError):
    """El proveedor no responde o no está configurado."""


class ProveedorTimeout(ProveedorNoDisponible):
    """El proveedor tardó más de lo permitido en responder."""


class ProveedorHTTPError(ProveedorError):
    """El proveedor devolvió una respuesta HTTP no exitosa."""

    def __init__(
        self, status_code: int, body: str, url: str, mensaje: str | None = None
    ) -> None:
        super().__init__(mensaje or f"HTTP {status_code} en {url}: {body[:300]}")
        self.status_code = status_code
        self.body = body
        self.url = url


class ProveedorModeloDePago(ProveedorHTTPError):
    """El modelo existe pero la clave (plan gratuito) no puede usarlo."""


class ProveedorCuotaAgotada(ProveedorHTTPError):
    """Se superó el límite de peticiones del plan (por minuto o por día)."""


class ProveedorClaveInvalida(ProveedorHTTPError):
    """El proveedor rechazó la API Key."""


class ProveedorRespuestaError(ProveedorError):
    """La respuesta no tiene el formato esperado."""


class ProveedorConfigError(ProveedorError):
    """Falta configuración obligatoria (por ejemplo, la API Key)."""


@dataclass(frozen=True)
class ModeloIA:
    """Modelo disponible en un proveedor, con un nombre legible."""

    id: str
    nombre: str
    detalle: str = ""


@dataclass(frozen=True)
class Imagen:
    """Una foto en memoria para el modelo. Nunca se escribe en disco."""

    tipo: str  # image/jpeg, image/png o image/webp
    datos: bytes

    @property
    def base64(self) -> str:
        return base64.b64encode(self.datos).decode("ascii")

    @property
    def url(self) -> str:
        return f"data:{self.tipo};base64,{self.base64}"


@runtime_checkable
class ProveedorIA(Protocol):
    """Interfaz mínima que consume el intérprete del agente."""

    @property
    def model(self) -> str:
        """Identificador del modelo activo."""

    def generate(
        self,
        prompt: str,
        *,
        model: str | None = None,
        format_json: bool = False,
        options: dict[str, Any] | None = None,
        keep_alive: str | None = None,
        timeout: float | None = None,
        imagenes: Sequence[Imagen] = (),
    ) -> str:
        """Genera texto a partir de un prompt y, si el modelo ve, de imágenes."""

    def list_models(self) -> list[Any]:
        """Lista los modelos disponibles."""

    def check_model(self, name: str, *, timeout_s: float = 60.0) -> None:
        """Comprueba que el modelo existe y responde."""

    def with_model(self, nuevo_modelo: str) -> "ProveedorIA":
        """Devuelve otro proveedor equivalente con otro modelo."""

    def close(self) -> None:
        """Libera recursos de red."""


def url_en_este_equipo(url: str) -> bool:
    """True si la URL apunta a este mismo ordenador."""
    host = (urlparse(url if "//" in url else f"//{url}").hostname or "").lower()
    return host in ("localhost", "::1") or host.startswith("127.")


def modelo_en_la_nube(modelo: str) -> bool:
    """Ollama sirve modelos «…-cloud» desde localhost, pero corren fuera."""
    return modelo.lower().endswith(("-cloud", ":cloud"))


def es_local(proveedor: Any) -> bool:
    """Si lo que se envía al proveedor se queda en este equipo.

    Ante la duda es False: los datos personales no se envían.
    """
    return getattr(proveedor, "es_local", False) is True


# Familias que aceptan imágenes según su documentación. Ante la duda, no: es
# mejor no ofrecer la foto que fallar después de elegirla.
_CON_VISION = re.compile(
    r"gemini|gpt-4o|gpt-4\.1|gpt-5|claude-|llama-4|pixtral|gemma-?3|gemma-?4"
    r"|[-_/]vl\b|\bvl[-_:]|vision|llava|minicpm-v",
    re.I,
)


def modelo_con_vision(modelo: str) -> bool:
    return bool(_CON_VISION.search(modelo or ""))


def admite_imagenes(proveedor: Any) -> bool:
    """Si se puede ofrecer la opción de foto con este proveedor."""
    return getattr(proveedor, "admite_imagenes", False) is True


def nombre_de_modelo(modelo: Any) -> str:
    """Normaliza los distintos formatos de modelo (Ollama u OpenAI)."""
    if isinstance(modelo, str):
        return modelo
    if isinstance(modelo, dict):
        for key in ("name", "id"):
            value = modelo.get(key)
            if isinstance(value, str) and value:
                return value
        return str(modelo)
    for attr in ("name", "id"):
        value = getattr(modelo, attr, None)
        if isinstance(value, str) and value:
            return value
    return str(modelo)
