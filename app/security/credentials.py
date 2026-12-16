"""Almacenamiento seguro de credenciales.

En Windows se usa el Administrador de credenciales a través de ``keyring``.
La API Key nunca se guarda en ``.env`` ni en ``settings.json``.

Si ``keyring`` no está instalado (por ejemplo, en un entorno mínimo de
pruebas), la lectura cae a variables de entorno y el guardado lanza un
error claro en vez de escribir la clave en texto plano.
"""

from __future__ import annotations

import os

from app.entorno import NOMBRE_ANTIGUO, NOMBRE_APP, nombres_env

_SERVICIO = NOMBRE_APP
# Servicio del llavero hasta la 0.2.x: se lee y se copia al nuevo.
_SERVICIO_ANTIGUO = NOMBRE_ANTIGUO

# Claves de las fuentes de búsqueda de alimentos (Ajustes → Búsqueda).
SERVICIOS_BUSQUEDA = ("usda", "tavily")


class CredentialError(Exception):
    """No se pudo leer o guardar una credencial."""


def _keyring():
    try:
        import keyring  # type: ignore[import-not-found]
    except ImportError:
        return None
    return keyring


def keyring_disponible() -> bool:
    return _keyring() is not None


def _nombre_usuario(proveedor: str) -> str:
    return f"api_key:{proveedor}"


def _variables_entorno(proveedor: str) -> tuple[str, ...]:
    # Solo variables propias de la app. No se usa OPENAI_API_KEY como
    # respaldo: esa clave puede pertenecer a otra herramienta y no debe
    # enviarse a un servidor configurado por el usuario.
    propia = nombres_env(f"API_KEY_{proveedor.upper()}")
    generica = nombres_env("API_KEY")
    if proveedor == "openai_compatible":
        return generica
    if proveedor in SERVICIOS_BUSQUEDA:
        # Nunca la clave genérica de IA: se enviaría a USDA o a Tavily.
        return propia
    return propia + generica


def leer_api_key(proveedor: str) -> str | None:
    """Devuelve la clave del proveedor, o None si no está configurada."""
    kr = _keyring()
    if kr is not None:
        try:
            valor = kr.get_password(_SERVICIO, _nombre_usuario(proveedor))
        except Exception:  # keyring puede fallar si no hay backend
            valor = None
        if valor:
            return valor
        valor = _migrar_de_servicio_antiguo(kr, proveedor)
        if valor:
            return valor
    for var in _variables_entorno(proveedor):
        valor = os.getenv(var, "").strip()
        if valor:
            return valor
    return None


def _migrar_de_servicio_antiguo(kr, proveedor: str) -> str | None:
    """Lee la clave guardada como «NutricionAgent» y la copia al nuevo nombre.

    La entrada antigua no se borra: una instalación 0.2.x sigue funcionando.
    """
    try:
        valor = kr.get_password(_SERVICIO_ANTIGUO, _nombre_usuario(proveedor))
    except Exception:
        return None
    if not valor:
        return None
    try:
        kr.set_password(_SERVICIO, _nombre_usuario(proveedor), valor)
    except Exception:
        pass  # se seguirá leyendo del servicio antiguo
    return valor


def guardar_api_key(proveedor: str, api_key: str) -> None:
    """Guarda la clave en el llavero del sistema."""
    api_key = api_key.strip()
    if not api_key:
        raise CredentialError("La API Key no puede estar vacía.")
    kr = _keyring()
    if kr is None:
        raise CredentialError(
            "El llavero del sistema no está disponible (falta 'keyring'). "
            "Instálalo o define NUTRITIONAGENT_API_KEY en el entorno."
        )
    try:
        kr.set_password(_SERVICIO, _nombre_usuario(proveedor), api_key)
    except Exception as exc:
        raise CredentialError(f"No se pudo guardar la API Key: {exc}") from exc


def borrar_api_key(proveedor: str) -> None:
    kr = _keyring()
    if kr is None:
        return
    # También la copia antigua: si no, se volvería a migrar al leerla.
    for servicio in (_SERVICIO, _SERVICIO_ANTIGUO):
        try:
            kr.delete_password(servicio, _nombre_usuario(proveedor))
        except Exception:
            # No existir no es un error para el usuario.
            pass


def api_key_configurada(proveedor: str) -> bool:
    return bool(leer_api_key(proveedor))
