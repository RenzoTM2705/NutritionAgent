"""Piezas comunes de los buscadores de literatura: red, reintento y consultas."""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Optional

import requests

from app.search.base import USER_AGENT, BusquedaError

logger = logging.getLogger(__name__)

# Palabras que matizan la pregunta pero no la definen: se quitan al relajar.
GENERICAS = frozenset(
    """effect effects impact safety safe risk risks benefit benefits healthy health people adult adults
    intake consumption daily requirement requirements recommendation recommendations improve improves
    increase increases decrease decreases reduction reduce reduces function outcome outcomes supplementation
    supplement supplements diet dietary body human humans association evidence use powder treatment cure
    training individuals level levels disease""".split()
)
_VACIAS_EN = frozenset(
    "the a an of in on for and or to with is are does do can by from at as what how much many per not".split()
)


def terminos(consulta: str, maximo: int = 6) -> list[str]:
    """Palabras significativas de la consulta, en orden y sin operadores."""
    salida: list[str] = []
    for p in re.findall(r"[^\W_]+(?:-[^\W_]+)*", (consulta or "").casefold()):
        if len(p) > 1 and p not in _VACIAS_EN and p not in salida:
            salida.append(p)
    return salida[:maximo]


def pasos(consulta: str) -> list[tuple[list[str], bool]]:
    """Consultas de la más estricta a la más amplia: (términos, solo síntesis).

    PubMed devuelve 0 resultados con consultas muy largas. Nunca se quita el
    primer término: sin él los resultados tratarían de otra cosa.
    """
    todos = terminos(consulta)
    if not todos:
        return []
    clave = [t for i, t in enumerate(todos) if i == 0 or t not in GENERICAS]
    orden = [(todos, True), (clave, True), (clave, False), (clave[:2], True), (clave[:2], False)]
    salida: list[tuple[list[str], bool]] = []
    for paso in orden:
        if paso not in salida:
            salida.append(paso)
    return salida


def pedir(
    url: str,
    parametros: dict[str, Any],
    *,
    nombre: str,
    timeout_s: float = 12.0,
    session: Optional[requests.Session] = None,
) -> requests.Response:
    """GET con un solo reintento ante fallos de red, 429 o 5xx."""
    sesion = session or requests.Session()
    for intento in range(2):
        try:
            resp = sesion.get(
                url, params=parametros, headers={"User-Agent": USER_AGENT}, timeout=timeout_s
            )
        except requests.RequestException as exc:
            logger.warning("%s no respondió: %s", nombre, type(exc).__name__)
            if intento:
                raise BusquedaError(f"{nombre} no respondió.") from exc
            continue
        if (resp.status_code == 429 or resp.status_code >= 500) and not intento:
            time.sleep(1.0)
            continue
        if resp.status_code >= 400:
            raise BusquedaError(f"{nombre} devolvió un error ({resp.status_code}).")
        return resp
    raise BusquedaError(f"{nombre} no respondió.")
