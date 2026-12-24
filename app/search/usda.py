"""Cliente de USDA FoodData Central (https://fdc.nal.usda.gov).

Base de datos oficial del Departamento de Agricultura de EE. UU., de dominio
público (CC0). Es la mejor fuente para alimentos genéricos ("quinoa, cooked",
"avocado, raw"). Los valores de los tipos usados aquí (Foundation, SR Legacy
y Survey) vienen por 100 g.

- Requiere una API Key gratuita de data.gov. Sin clave se usa ``DEMO_KEY``,
  que USDA permite para probar pero con límites bajos (30 consultas/hora).
- Está en inglés: la consulta debe llegar traducida (ver traduccion.py).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import requests

from app.models.nutrientes import NUTRIENTES_EXTRA
from app.search.base import (
    MAX_KCAL,
    MAX_MACRO,
    USER_AGENT,
    BusquedaError,
    CandidatoAlimento,
    numero,
)

logger = logging.getLogger(__name__)

URL_BUSQUEDA = "https://api.nal.usda.gov/fdc/v1/foods/search"
URL_ALIMENTO = "https://fdc.nal.usda.gov/food-details/{fdc_id}/nutrients"
DEMO_KEY = "DEMO_KEY"
FUENTE = "USDA FoodData Central"
# Genéricos, sin productos de marca (para esos está Open Food Facts).
TIPOS = "Foundation,SR Legacy,Survey (FNDDS)"
_PRIORIDAD_TIPO = {"Foundation": 0, "SR Legacy": 1, "Survey (FNDDS)": 2}

# nutrientId de FDC. La energía puede venir como 1008 (Energy) o, en
# Foundation, solo con factores de Atwater (2048 específico, 2047 general).
_KCAL = (1008, 2048, 2047)
_PROTEINA = 1003
_GRASA = 1004
_CARBO = 1005
# Los azúcares son 2000 en SR Legacy y FNDDS, y 1063 en Foundation.
_EXTRAS = {
    "sodio_mg": (1093,),
    "potasio_mg": (1092,),
    "fosforo_mg": (1091,),
    "fibra_g": (1079,),
    "azucares_g": (2000, 1063),
    "grasa_saturada_g": (1258,),
}


def buscar_en_usda(
    consulta_en: str,
    *,
    api_key: Optional[str] = None,
    nombre_es: Optional[str] = None,
    limite: int = 6,
    timeout_s: float = 15.0,
    session: requests.Session | None = None,
) -> list[CandidatoAlimento]:
    """Busca alimentos genéricos por nombre en inglés."""
    texto = " ".join((consulta_en or "").split())
    if not texto:
        raise BusquedaError("Falta el nombre del alimento en inglés para USDA.")
    clave = (api_key or "").strip() or DEMO_KEY
    sesion = session or requests.Session()
    # La pasarela de api.data.gov devuelve a veces errores pasajeros (incluso
    # un 400 con una petición válida): se reintenta una vez. Clave rechazada
    # o límite agotado no se reintentan.
    for intento in (1, 2):
        try:
            resp = sesion.get(
                URL_BUSQUEDA,
                params={
                    "api_key": clave,
                    "query": texto,
                    "dataType": TIPOS,
                    "pageSize": max(limite * 3, 15),
                },
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=timeout_s,
            )
        except requests.RequestException as exc:
            # El texto de la excepción lleva la URL con la clave: no se registra.
            logger.warning("USDA no respondió (intento %s): %s", intento, type(exc).__name__)
            if intento == 2:
                raise BusquedaError("USDA no respondió. Revisa tu conexión.") from exc
            continue
        if resp.status_code < 400 or resp.status_code in (401, 403, 429) or intento == 2:
            break
        logger.info("USDA devolvió %s; se reintenta una vez.", resp.status_code)

    if resp.status_code == 429:
        if clave == DEMO_KEY:
            raise BusquedaError(
                "USDA: se agotó el límite de la clave de prueba. Consigue una "
                "clave gratuita y pégala en Ajustes → Búsqueda."
            )
        raise BusquedaError("USDA: límite de consultas alcanzado; espera una hora.")
    if resp.status_code in (401, 403):
        raise BusquedaError("USDA rechazó la API Key. Revísala en Ajustes → Búsqueda.")
    # Sin el texto de requests: incluye la URL, y en ella la API Key.
    if resp.status_code >= 400:
        raise BusquedaError(
            f"USDA devolvió un error (HTTP {resp.status_code}). Vuelve a intentarlo más tarde."
        )
    try:
        alimentos = resp.json().get("foods") or []
    except ValueError as exc:
        raise BusquedaError("USDA devolvió una respuesta que no se pudo leer.") from exc

    # Primero los alimentos de referencia (crudos, cocidos) y después los
    # platos de encuestas (FNDDS: "avocado dressing"). sorted() es estable:
    # dentro de cada tipo se respeta la relevancia de USDA.
    alimentos = sorted(
        (a for a in alimentos if isinstance(a, dict)),
        key=lambda a: _PRIORIDAD_TIPO.get(str(a.get("dataType")), len(_PRIORIDAD_TIPO)),
    )
    salida: list[CandidatoAlimento] = []
    vistos: set[str] = set()
    for alimento in alimentos:
        if not isinstance(alimento, dict):
            continue
        candidato = _candidato(alimento, nombre_es)
        if candidato is None or candidato.nombre.casefold() in vistos:
            continue
        vistos.add(candidato.nombre.casefold())
        salida.append(candidato)
        if len(salida) >= limite:
            break
    return salida


def _candidato(alimento: dict[str, Any], nombre_es: Optional[str]) -> CandidatoAlimento | None:
    descripcion = str(alimento.get("description") or "").strip()
    if not descripcion:
        return None
    valores: dict[int, tuple[float, str]] = {}
    for n in alimento.get("foodNutrients") or []:
        if not isinstance(n, dict):
            continue
        try:
            id_ = int(n.get("nutrientId"))
        except (TypeError, ValueError):
            continue
        if id_ in valores or n.get("value") is None:
            continue
        valores[id_] = (n.get("value"), str(n.get("unitName") or "").upper())

    kcal = None
    for id_ in _KCAL:
        if id_ in valores and valores[id_][1] == "KCAL":
            kcal = numero(valores[id_][0], MAX_KCAL)
            if kcal is not None:
                break
    if kcal is None:
        return None

    def macro(id_: int) -> Optional[float]:
        if id_ not in valores or valores[id_][1] != "G":
            return None
        return numero(valores[id_][0], MAX_MACRO)

    extras: dict[str, Optional[float]] = {}
    for n in NUTRIENTES_EXTRA:
        for id_ in _EXTRAS[n.campo]:
            if id_ in valores and valores[id_][1] == n.unidad.upper():
                extras[n.campo_por_100] = numero(valores[id_][0], n.maximo_por_100)
                break

    fdc_id = alimento.get("fdcId")
    return CandidatoAlimento(
        nombre=descripcion[:120],
        marca=None,
        unidad_base="g",
        kcal_por_100=kcal,
        proteina_g_por_100=macro(_PROTEINA),
        grasa_g_por_100=macro(_GRASA),
        carbo_g_por_100=macro(_CARBO),
        codigo=f"FDC {fdc_id}: {descripcion}" if fdc_id else None,
        url=URL_ALIMENTO.format(fdc_id=fdc_id) if fdc_id else None,
        fuente=FUENTE,
        nombre_es=nombre_es,
        **extras,
    )
