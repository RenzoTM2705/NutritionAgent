"""Selección del proveedor de IA configurado."""

from __future__ import annotations

from app.config import AISettings
from app.ollama_client import OllamaClient
from app.providers.base import ProveedorIA
from app.providers.openai_compat import OpenAICompatibleClient
from app.security.credentials import leer_api_key
from app.settings_store import AjustesApp


def crear_proveedor(
    ajustes: AjustesApp | AISettings,
    *,
    api_key: str | None = None,
) -> ProveedorIA | None:
    """Devuelve el cliente del proveedor configurado, o None en modo local.

    Un proveedor remoto sin clave no falla aquí: falla al usarlo, con un
    mensaje que la UI puede mostrar en Ajustes. Así la app abre igual y
    el usuario puede completar la configuración.

    ``api_key`` permite probar una clave escrita en el formulario sin
    guardarla todavía. Si es ``None`` se usa la clave del llavero.
    """
    if ajustes.proveedor == "ninguno":
        return None
    if ajustes.proveedor == "openai_compatible":
        clave = (
            api_key
            if api_key is not None
            else leer_api_key("openai_compatible")
        )
        return OpenAICompatibleClient(ajustes.openai, api_key=clave)
    return OllamaClient(ajustes.ollama)
