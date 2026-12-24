"""Ajustes persistentes de la aplicación.

Los ajustes de IA y de la interfaz se guardan en el directorio de datos
de la aplicación del sistema (``%LOCALAPPDATA%\\NutritionAgent`` en
Windows), nunca junto a la bóveda. Así mover o borrar la carpeta de datos
no arrastra la configuración ni deja un ``settings.json`` dentro de una
bóveda de Obsidian. La API Key no se guarda aquí: vive en el llavero del
sistema (ver ``app.security.credentials``).

``NUTRITIONAGENT_SETTINGS_DIR`` permite redirigir el directorio (lo usan
las pruebas). Si existe un ``settings.json`` antiguo junto a la carpeta
de datos, se migra en la primera lectura.

El archivo es tolerante a fallos: si está corrupto se aparta y se usan
los valores por defecto, para que la UI siempre pueda abrirse.
"""

from __future__ import annotations

import json
import logging
import os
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
from app.entorno import NOMBRE_APP, getenv_app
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


class AjustesBusqueda(BaseModel):
    """Fuentes de búsqueda de alimentos. Las claves viven en el llavero."""

    open_food_facts: bool = True
    usda: bool = True
    web: bool = True
    literatura: bool = True


class AjustesAsistente(BaseModel):
    """Lo que el asistente recuerda para no insistir. No contiene comidas."""

    ejemplos: bool = True  # los ejemplos de la pantalla de bienvenida
    descubiertas: list[str] = Field(default_factory=list)
    descartes: dict[str, int] = Field(default_factory=dict)


class AjustesApp(BaseModel):
    """Preferencias de usuario que sobreviven al cierre de la app."""

    proveedor: Literal["ollama", "openai_compatible", "ninguno"] = "ollama"
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    openai: OpenAICompatSettings = Field(default_factory=OpenAICompatSettings)
    tema: Literal["sistema", "claro", "oscuro"] = "oscuro"
    columnas_alimentos: list[str] = Field(
        default_factory=lambda: list(COLUMNAS_ALIMENTOS)
    )
    carpeta_datos: str | None = None
    aviso_privacidad_aceptado: bool = False
    busqueda: AjustesBusqueda = Field(default_factory=AjustesBusqueda)
    # El chat propone qué comer al abrirse y el siguiente paso tras responder.
    sugerencias_proactivas: bool = True
    asistente: AjustesAsistente = Field(default_factory=AjustesAsistente)

    def a_ai_settings(self) -> AISettings:
        return AISettings(
            proveedor=self.proveedor,
            ollama=self.ollama,
            openai=self.openai,
        )


def _appdata_dir() -> Path:
    """Directorio de configuración de la app en el sistema."""
    override = getenv_app("SETTINGS_DIR").strip()
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.getenv("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / NOMBRE_APP


def _ruta_ajustes_antigua(settings: Settings) -> Path:
    """Ubicación anterior: junto a la carpeta de datos (dentro de la bóveda)."""
    return settings.data_dir.parent / "settings.json"


def ruta_cache_investigacion() -> Path:
    return _appdata_dir() / "cache" / "investigacion.sqlite3"


def ruta_extensiones() -> Path:
    return _appdata_dir() / "extensiones"


def ruta_ajustes(settings: Settings) -> Path:
    return _appdata_dir() / "settings.json"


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


def _leer_archivo(path: Path) -> AjustesApp:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return AjustesApp.model_validate(raw)


def _migrar_desde_ubicacion_antigua(settings: Settings, path: Path) -> AjustesApp | None:
    """Lee un settings.json antiguo junto a los datos y lo copia al nuevo."""
    antigua = _ruta_ajustes_antigua(settings)
    if antigua == path or not antigua.exists():
        return None
    try:
        ajustes = _leer_archivo(antigua)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        logger.warning("No se pudo migrar el settings.json antiguo: %s", exc)
        _apartar_corrupto(antigua)
        return None
    try:
        guardar_ajustes(settings, ajustes)
        logger.info("Ajustes migrados de %s a %s", antigua, path)
    except OSError:
        logger.exception("No se pudieron copiar los ajustes a su nueva ubicación")
    return ajustes


def cargar_ajustes(settings: Settings) -> AjustesApp:
    """Carga los ajustes; ante cualquier problema devuelve los defaults."""
    path = ruta_ajustes(settings)
    if not path.exists():
        migrados = _migrar_desde_ubicacion_antigua(settings, path)
        return migrados if migrados is not None else ajustes_por_defecto(settings)
    try:
        return _leer_archivo(path)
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
