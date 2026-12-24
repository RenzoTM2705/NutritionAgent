"""Pasar las fuentes al modelo y leer su JSON. Lo usan preguntas y recetas."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urlparse

from app.search.base import BusquedaError, json_de_respuesta

logger = logging.getLogger(__name__)

_LEER_PAGINAS = """Antes de responder, abre y lee completas estas páginas \
con la herramienta de contexto de URL (los fragmentos de abajo son solo un \
anticipo; usa el texto completo de cada página). Las páginas siguen la misma \
numeración que los fragmentos:
{urls}

"""
_MARCA = re.compile(r"<{2,}|>{2,}")


def host(url: str) -> str:
    return (urlparse(url).hostname or "web").removeprefix("www.")


def delimitar(n: int, titulo: str, texto: str) -> str:
    """Una fuente entre marcas, para que el modelo la trate como datos.

    Se quitan las marcas que traiga la página: no puede cerrar su bloque.
    """
    titulo, texto = _MARCA.sub(" ", titulo), _MARCA.sub(" ", texto)
    return f"<<<FUENTE {n}: {titulo}>>>\n{texto}\n<<<FIN FUENTE {n}>>>"


def generar(proveedor: Any, prompt: str, clave: str) -> dict[str, Any]:
    try:
        crudo = proveedor.generate(
            prompt,
            format_json=True,
            options={"temperature": 0, "num_predict": 2048},
            timeout=120,
        )
    except Exception as exc:
        logger.warning("La IA no respondió al investigar: %s", exc)
        raise BusquedaError(f"La IA no respondió: {exc}") from exc
    datos = json_de_respuesta(crudo, clave)
    if datos is None:
        raise BusquedaError(
            "El modelo no devolvió la respuesta en el formato esperado. Prueba "
            "de nuevo o elige otro modelo en Configuración → Inteligencia artificial."
        )
    return datos


def generar_leyendo(
    proveedor: Any, prompt: str, clave: str, urls: dict[int, str], avisos: list[str]
) -> dict[str, Any]:
    """Como generar(), pero con Gemini abre antes las páginas de ``urls``.

    Si URL Context falla (cuota, páginas que no se dejan leer), se responde
    con el texto de la búsqueda, como con cualquier otro proveedor.
    """
    if not urls or not getattr(proveedor, "admite_url_context", False):
        return generar(proveedor, prompt, clave)
    lista = "\n".join(f"[{n}] {u}" for n, u in urls.items())
    try:
        crudo, estados = proveedor.leer_urls(_LEER_PAGINAS.format(urls=lista) + prompt, timeout=120)
    except Exception as exc:
        logger.warning("URL Context falló; se usa el texto de la búsqueda: %s", exc)
        return generar(proveedor, prompt, clave)
    datos = json_de_respuesta(crudo, clave)
    if datos is None:
        return generar(proveedor, prompt, clave)
    leidas = sum(1 for e in estados.values() if e.endswith("SUCCESS"))
    if estados and leidas < len(urls):
        avisos.append(
            f"Se leyeron completas {leidas} de {len(urls)} páginas; "
            "del resto se usó el extracto del buscador."
        )
    return datos
