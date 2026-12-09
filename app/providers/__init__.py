"""Proveedores de IA: local (Ollama) y remoto compatible con OpenAI.

La fábrica vive en ``app.providers.factory`` para evitar importaciones
circulares con el cliente de Ollama.
"""

from app.providers.base import (
    ModeloIA,
    ProveedorConfigError,
    ProveedorError,
    ProveedorHTTPError,
    ProveedorIA,
    ProveedorNoDisponible,
    ProveedorRespuestaError,
    ProveedorTimeout,
    nombre_de_modelo,
)
from app.providers.openai_compat import OpenAICompatibleClient

__all__ = [
    "ModeloIA",
    "OpenAICompatibleClient",
    "ProveedorConfigError",
    "ProveedorError",
    "ProveedorHTTPError",
    "ProveedorIA",
    "ProveedorNoDisponible",
    "ProveedorRespuestaError",
    "ProveedorTimeout",
    "nombre_de_modelo",
]
