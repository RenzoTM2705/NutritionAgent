"""Ajustes persistentes de la aplicación.

Los ajustes de IA y de la interfaz se guardan en un JSON junto a la
carpeta de datos. La API Key no se guarda aquí: vive en el llavero del
sistema (ver ``app.security.credentials``).

El archivo es tolerante a fallos: si está corrupto se aparta y se usan
los valores por defecto, para que la UI siempre pueda abrirse.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.config import (
    AISettings,
    OllamaSettings,
    OpenAICompatSettings,
    Settings,
)
from app.storage.fs import atomic_write_text

logger = logging.getLogger(__name__)

COLUMNAS_ALIMENTOS = [
    "nombre",
    "marca",
    "unidad_base",
    "kcal_por_100",
    "proteina_g_por_100",
    "grasa_g_por_100",
    "carbo_g_por_100",
    "fuente",
    "notas",
]


class AjustesApp(BaseModel):
    """Preferencias de usuario que sobreviven al cierre de la app."""

    proveedor: Literal["ollama", "openai_compatible", "ninguno"] = "ollama"
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    openai: OpenAICompatSettings = Field(default_factory=OpenAICompatSettings)
    tema: Literal["sistema", "claro", "oscuro"] = "sistema"
    columnas_alimentos: list[str] = Field(
        default_factory=lambda: list(COLUMNAS_ALIMENTOS)
    )
    carpeta_datos: str | None = None
    aviso_privacidad_aceptado: bool = False

    def a_ai_settings(self) -> AISettings:
        return AISettings(
            proveedor=self.proveedor,
            ollama=self.ollama,
            openai=self.openai,
        )


def ruta_ajustes(settings: Settings) -> Path:
    return settings.data_dir.parent / "settings.json"


def ajustes_por_defecto(settings: Settings) -> AjustesApp:
    return AjustesApp(
        proveedor=settings.ai.proveedor,
        ollama=settings.ai.ollama,
        openai=settings.ai.openai,
    )


def _apartar_corrupto(path: Path) -> None:
    try:
        destino = path.with_suffix(
            f".roto-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        )
        path.replace(destino)
        logger.warning("Ajustes corruptos apartados en %s", destino)
    except OSError:
        logger.exception("No se pudo apartar el archivo de ajustes corrupto")


def cargar_ajustes(settings: Settings) -> AjustesApp:
    """Carga los ajustes; ante cualquier problema devuelve los defaults."""
    path = ruta_ajustes(settings)
    if not path.exists():
        return ajustes_por_defecto(settings)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return AjustesApp.model_validate(raw)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        logger.warning("No se pudieron leer los ajustes: %s", exc)
        _apartar_corrupto(path)
        return ajustes_por_defecto(settings)


def guardar_ajustes(settings: Settings, ajustes: AjustesApp) -> Path:
    path = ruta_ajustes(settings)
    atomic_write_text(
        path,
        json.dumps(ajustes.model_dump(mode="json"), ensure_ascii=False, indent=2),
    )
    return path


def resolver_data_dir(settings: Settings, ajustes: AjustesApp) -> Path:
    """Carpeta de la bóveda elegida por el usuario (o la de configuración)."""
    if not ajustes.carpeta_datos:
        return settings.data_dir
    p = Path(ajustes.carpeta_datos).expanduser()
    if not p.is_absolute():
        p = (settings.project_root / p).resolve()
    return p
