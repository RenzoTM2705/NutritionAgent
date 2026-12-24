"""Arranque compartido de la aplicación.

Construye la configuración, la bóveda, el proveedor de IA y el servicio
del agente. Tanto la CLI como la app de escritorio deben arrancar por aquí
para no duplicar reglas.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.config import Settings, get_settings
from app.entorno import migrar_carpeta_antigua
from app.extensions.gestor import GestorExtensiones
from app.providers.base import ProveedorIA
from app.providers.factory import crear_proveedor
from app.search import BuscadorAlimentos, OpcionesBusqueda
from app.security.credentials import leer_api_key
from app.services.agent_service import AgentService
from app.settings_store import (
    AjustesApp,
    cargar_ajustes,
    guardar_ajustes,
    resolver_data_dir,
    ruta_cache_investigacion,
    ruta_extensiones,
)
from app.storage.cache import CacheInvestigacion
from app.storage.vault import Vault

logger = logging.getLogger(__name__)


def configurar_logging(level: str = "INFO") -> None:
    """Configura logging una sola vez, respetando LOG_LEVEL."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=getattr(logging, level.upper(), logging.INFO),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    else:
        root.setLevel(getattr(logging, level.upper(), logging.INFO))


def _crear_vault(data_dir: Path) -> Vault:
    data_dir.mkdir(parents=True, exist_ok=True)
    base = data_dir.parent
    return Vault(data_dir, base / "backups", root_for_backup=base)


def _crear_servicio(
    vault: Vault,
    proveedor: ProveedorIA | None,
    ajustes: Callable[[], AjustesApp],
    extensiones: GestorExtensiones,
) -> AgentService:
    """Servicio con el buscador de alimentos ya configurado.

    Las opciones se leen en cada búsqueda (``ajustes`` es una función), así
    que activar o desactivar fuentes en Ajustes no exige reconstruir nada.
    """

    def opciones() -> OpcionesBusqueda:
        b = ajustes().busqueda
        return OpcionesBusqueda(
            open_food_facts=b.open_food_facts, usda=b.usda, web=b.web, literatura=b.literatura
        )

    buscador = BuscadorAlimentos(proveedor=proveedor, opciones=opciones, clave=leer_api_key)
    cache = CacheInvestigacion(ruta_cache_investigacion())
    return AgentService(vault, proveedor, buscador=buscador, cache=cache, extensiones=extensiones)


@dataclass
class AppContext:
    """Dependencias vivas de la aplicación."""

    settings: Settings
    ajustes: AjustesApp
    vault: Vault
    proveedor: ProveedorIA | None
    servicio: AgentService
    extensiones: GestorExtensiones

    @property
    def data_dir(self) -> Path:
        return self.vault.data_dir

    def guardar_ajustes(self, ajustes: AjustesApp) -> Path:
        """Persiste los ajustes y reconfigura bóveda y proveedor."""
        path = guardar_ajustes(self.settings, ajustes)
        self.ajustes = ajustes
        self.reconfigurar()
        return path

    def reconfigurar(self) -> None:
        data_dir = resolver_data_dir(self.settings, self.ajustes)
        data_dir.mkdir(parents=True, exist_ok=True)
        ai = self.ajustes.a_ai_settings()
        self.settings = self.settings.model_copy(
            update={"data_dir": data_dir, "ai": ai}
        )
        self.vault = _crear_vault(data_dir)
        if self.proveedor is not None:
            try:
                self.proveedor.close()
            except Exception:  # cerrar nunca debe romper la reconfiguración
                logger.debug("No se pudo cerrar el proveedor anterior", exc_info=True)
        self.proveedor = crear_proveedor(ai)
        self.servicio = _crear_servicio(self.vault, self.proveedor, lambda: self.ajustes, self.extensiones)

    def cerrar(self) -> None:
        if self.proveedor is not None:
            try:
                self.proveedor.close()
            except Exception:
                logger.debug("No se pudo cerrar el proveedor", exc_info=True)


def construir_contexto(settings: Settings | None = None) -> AppContext:
    # Ajustes de la versión «NutricionAgent» (en el .exe ya se hizo al leer el .env).
    migrar_carpeta_antigua()
    settings = settings or get_settings()
    configurar_logging(settings.log_level)
    ajustes = cargar_ajustes(settings)
    data_dir = resolver_data_dir(settings, ajustes)
    data_dir.mkdir(parents=True, exist_ok=True)
    vault = _crear_vault(data_dir)
    proveedor = crear_proveedor(ajustes)
    logger.info(
        "NutritionAgent listo: datos=%s proveedor=%s modelo=%s",
        data_dir,
        ajustes.proveedor,
        getattr(proveedor, "model", None),
    )
    ctx = AppContext(
        settings=settings.model_copy(
            update={"data_dir": data_dir, "ai": ajustes.a_ai_settings()}
        ),
        ajustes=ajustes,
        vault=vault,
        proveedor=proveedor,
        servicio=AgentService(vault, proveedor),
        # Las respuestas siguen a la bóveda si el usuario cambia de carpeta.
        extensiones=GestorExtensiones(ruta_extensiones(), lambda: ctx.vault.data_dir),
    )
    # El buscador lee ctx.ajustes en cada búsqueda, así ve los cambios.
    ctx.servicio = _crear_servicio(vault, proveedor, lambda: ctx.ajustes, ctx.extensiones)
    return ctx
