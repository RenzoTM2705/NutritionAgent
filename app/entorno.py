"""Nombre de la app, variables de entorno y migración desde «NutricionAgent».

La app se llamaba NutricionAgent hasta la 0.2.x. Este módulo solo usa la
biblioteca estándar para poder ejecutarse antes que ``app.config`` (que lee
el ``.env`` al importarse):

- ``getenv_app("DATA_DIR")`` lee ``NUTRITIONAGENT_DATA_DIR`` y, si no está,
  la variable antigua ``NUTRICIONAGENT_DATA_DIR``.
- ``migrar_carpeta_antigua()`` copia (nunca mueve ni borra) los datos de
  ``%LOCALAPPDATA%\\NutricionAgent`` a ``%LOCALAPPDATA%\\NutritionAgent``.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

NOMBRE_APP = "NutritionAgent"
NOMBRE_ANTIGUO = "NutricionAgent"

_PREFIJO = "NUTRITIONAGENT_"
_PREFIJO_ANTIGUO = "NUTRICIONAGENT_"


def getenv_app(nombre: str, defecto: str = "") -> str:
    """Valor de ``NUTRITIONAGENT_<nombre>``, o de la variable antigua."""
    for prefijo in (_PREFIJO, _PREFIJO_ANTIGUO):
        valor = os.getenv(prefijo + nombre)
        if valor is not None and valor.strip():
            return valor
    return defecto


def nombres_env(nombre: str) -> tuple[str, str]:
    """Nombre actual y antiguo de una variable (para mensajes y búsquedas)."""
    return (_PREFIJO + nombre, _PREFIJO_ANTIGUO + nombre)


def carpeta_local() -> Path:
    """Base de ``%LOCALAPPDATA%`` (o equivalente fuera de Windows)."""
    if os.name == "nt":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")


def _vacia(carpeta: Path) -> bool:
    return not carpeta.exists() or not any(carpeta.iterdir())


def _env_es_plantilla(env: Path, ejemplo: Path | None) -> bool:
    """True si el .env nuevo es la copia intacta de .env.example."""
    if ejemplo is None or not ejemplo.exists():
        return False
    try:
        return env.read_text(encoding="utf-8") == ejemplo.read_text(encoding="utf-8")
    except OSError:
        return False


def migrar_carpeta_antigua(
    base: Path | None = None, ejemplo_env: Path | None = None
) -> list[str]:
    """Copia lo que falte de la carpeta antigua a la nueva.

    Se copia elemento a elemento, para que funcione aunque el instalador ya
    haya creado la carpeta nueva (con un ``.env`` de plantilla y la bóveda
    vacía). Nunca sobrescribe datos del usuario en la carpeta nueva y nunca
    toca la antigua. Devuelve los elementos copiados.
    """
    if os.getenv(_PREFIJO + "SETTINGS_DIR") or os.getenv(_PREFIJO_ANTIGUO + "SETTINGS_DIR"):
        return []  # carpeta redirigida (pruebas o instalaciones portables)
    base = base or carpeta_local()
    antigua = base / NOMBRE_ANTIGUO
    nueva = base / NOMBRE_APP
    if not antigua.is_dir():
        return []
    copiados: list[str] = []
    try:
        nueva.mkdir(parents=True, exist_ok=True)
        datos_viejos = antigua / "data"
        datos_nuevos = nueva / "data"
        vault_nuevo = datos_nuevos / "vault"
        if datos_viejos.is_dir() and (_vacia(datos_nuevos) or _vacia(vault_nuevo)):
            shutil.copytree(datos_viejos, datos_nuevos, dirs_exist_ok=True)
            copiados.append("data")
        for nombre in ("settings.json", ".env"):
            origen = antigua / nombre
            destino = nueva / nombre
            if not origen.is_file():
                continue
            if destino.exists() and not (
                nombre == ".env" and _env_es_plantilla(destino, ejemplo_env)
            ):
                continue
            shutil.copy2(origen, destino)
            copiados.append(nombre)
    except OSError:
        logger.warning("No se pudieron copiar los datos de %s", antigua, exc_info=True)
    if copiados:
        logger.info("Datos copiados desde %s: %s", antigua, ", ".join(copiados))
    return copiados
