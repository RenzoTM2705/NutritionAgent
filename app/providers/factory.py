"""Selección del proveedor de IA configurado."""

from __future__ import annotations

from app.config import AISettings
from app.ollama_client import OllamaClient
from app.providers.base import ProveedorIA
from app.providers.openai_compat import OpenAICompatibleClient
from app.security.credentials import leer_api_key
from app.settings_store import AjustesApp


def crear_proveedor(ajustes: AjustesApp | AISettings) -> ProveedorIA | None:
    """Devuelve el cliente del proveedor configurado, o None en modo local.

    Un proveedor remoto sin clave no falla aquí: falla al usarlo, con un
    mensaje que la UI puede mostrar en Ajustes. Así la app abre igual y
    el usuario puede completar la configuración.
    """
    if ajustes.proveedor == "ninguno":
        return None
    if ajustes.proveedor == "openai_compatible":
        return OpenAICompatibleClient(
            ajustes.openai,
            api_key=leer_api_key("openai_compatible"),
        )
    return OllamaClient(ajustes.ollama)
