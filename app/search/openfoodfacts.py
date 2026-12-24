"""Cliente mínimo de Open Food Facts (https://world.openfoodfacts.org).

Base de datos abierta de alimentos, sin API Key. Devuelve valores por 100 g
o 100 ml, el mismo formato que guarda la bóveda.

- Primero usa el buscador nuevo (search.openfoodfacts.org), que también
  encuentra alimentos genéricos ("arroz blanco cocido").
- Si falla, prueba el buscador clásico, que limita la frecuencia de uso.
- Nunca inventa valores: un nutriente que no viene queda en ``None``.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional

import requests

from app.models.nutrientes import NUTRIENTES_EXTRA, g_a_mg, sal_g_a_sodio_mg
from app.search.base import (
    MAX_KCAL as _MAX_KCAL,
    MAX_MACRO as _MAX_MACRO,
    USER_AGENT,
    BusquedaError,
    CandidatoAlimento,
    numero as _numero_base,
)

logger = logging.getLogger(__name__)

URL_BUSCADOR = "https://search.openfoodfacts.org/search"
URL_CLASICA = "https://world.openfoodfacts.org/cgi/search.pl"
URL_CODIGO = "https://world.openfoodfacts.org/api/v2/product/{codigo}.json"
URL_PRODUCTO = "https://world.openfoodfacts.org/product/{codigo}"
CAMPOS = "code,product_name,brands,nutriments,product_quantity_unit"
KJ_POR_KCAL = 4.184
# Campo del dominio -> clave de Open Food Facts. OFF da todo en gramos,
# también los minerales.
_EXTRAS = {
    "sodio_mg": "sodium_100g",
    "potasio_mg": "potassium_100g",
    "fosforo_mg": "phosphorus_100g",
    "fibra_g": "fiber_100g",
    "azucares_g": "sugars_100g",
    "grasa_saturada_g": "saturated-fat_100g",
}


def buscar_en_open_food_facts(
    consulta: str,
    *,
    limite: int = 6,
    timeout_s: float = 15.0,
    session: requests.Session | None = None,
) -> list[CandidatoAlimento]:
    """Busca alimentos por nombre. Solo devuelve los que traen kcal."""
    texto = " ".join((consulta or "").split())
    if not texto:
        raise BusquedaError("Escribe qué alimento quieres buscar.")
    sesion = session or requests.Session()
    cabeceras = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    pedidos = max(limite * 3, 15)  # se piden más porque muchos no traen kcal

    for nombre, url, params, clave in (
        (
            "buscador",
            URL_BUSCADOR,
            {"q": texto, "page_size": pedidos, "langs": "es", "fields": CAMPOS},
            "hits",
        ),
        (
            "clásico",
            URL_CLASICA,
            {
                "search_terms": texto,
                "search_simple": 1,
                "action": "process",
                "json": 1,
                "page_size": pedidos,
                "fields": CAMPOS,
            },
            "products",
        ),
    ):
        try:
            resp = sesion.get(url, params=params, headers=cabeceras, timeout=timeout_s)
            resp.raise_for_status()
            productos = resp.json().get(clave) or []
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Open Food Facts (%s) falló: %s", nombre, exc)
            continue
        return _candidatos(productos, limite)

    raise BusquedaError(
        "No se pudo consultar Open Food Facts. Revisa tu conexión a internet "
        "e inténtalo de nuevo en unos minutos."
    )


def es_codigo_barras(texto: str) -> bool:
    """EAN-8, UPC-A, EAN-13 o GTIN-14, con o sin espacios o guiones."""
    return re.fullmatch(r"\d{8}|\d{12,14}", _solo_codigo(texto)) is not None


def _solo_codigo(texto: str) -> str:
    return re.sub(r"[\s-]", "", texto or "")


def _digito_control_valido(codigo: str) -> bool:
    suma = sum(
        int(d) * (3 if i % 2 else 1) for i, d in enumerate(reversed(codigo))
    )
    return suma % 10 == 0


def buscar_por_codigo(
    codigo: str,
    *,
    timeout_s: float = 15.0,
    session: requests.Session | None = None,
) -> list[CandidatoAlimento]:
    """Producto con ese código de barras; lista vacía si no está en la base.

    A diferencia de la búsqueda por nombre, se devuelve aunque no traiga
    kcal: el código identifica el producto y el resto se puede escribir.
    """
    limpio = _solo_codigo(codigo)
    if not es_codigo_barras(limpio):
        raise BusquedaError("Un código de barras tiene 8, 12, 13 o 14 números.")
    if not _digito_control_valido(limpio):
        raise BusquedaError(
            f"El código {limpio} no es válido: revisa los números, alguno está cambiado."
        )
    sesion = session or requests.Session()
    try:
        resp = sesion.get(
            URL_CODIGO.format(codigo=limpio),
            params={"fields": CAMPOS + ",product_name_es"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=timeout_s,
        )
        if resp.status_code == 404:  # producto desconocido
            return []
        if resp.status_code == 429:
            raise BusquedaError("Open Food Facts: demasiadas consultas; espera un minuto.")
        resp.raise_for_status()
        datos = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Open Food Facts (código) falló: %s", exc)
        raise BusquedaError(
            "No se pudo consultar Open Food Facts. Revisa tu conexión a internet."
        ) from exc
    producto = datos.get("product") if isinstance(datos, dict) else None
    if not isinstance(producto, dict) or not producto:
        return []
    producto = dict(producto)
    producto.setdefault("code", limpio)
    producto["product_name"] = (
        _texto(producto.get("product_name_es"))
        or _texto(producto.get("product_name"))
        or f"Producto {limpio}"
    )
    candidato = _candidato(producto)
    if candidato is None:
        return []
    if candidato.kcal_por_100 is None:
        candidato.avisos.append("La ficha no trae calorías: cópialas de la etiqueta.")
    return [candidato]


def _extras(n: dict[str, Any]) -> dict[str, Optional[float]]:
    salida: dict[str, Optional[float]] = {}
    for nutriente in NUTRIENTES_EXTRA:
        maximo = nutriente.maximo_por_100
        gramos = _numero(n.get(_EXTRAS[nutriente.campo]), 100.0)
        if nutriente.unidad == "mg":
            valor = g_a_mg(gramos)
            if valor is None and nutriente.campo == "sodio_mg":
                # Muchas etiquetas declaran sal en lugar de sodio.
                valor = sal_g_a_sodio_mg(_numero(n.get("salt_100g"), 100.0))
        else:
            valor = gramos
        salida[nutriente.campo_por_100] = _numero(valor, maximo)
    return salida


def _candidatos(productos: list[Any], limite: int) -> list[CandidatoAlimento]:
    vistos: set[tuple[str, Optional[str], float]] = set()
    salida: list[CandidatoAlimento] = []
    for producto in productos:
        if not isinstance(producto, dict):
            continue
        candidato = _candidato(producto)
        if candidato is None or candidato.kcal_por_100 is None:
            continue
        clave = (
            candidato.nombre.casefold(),
            (candidato.marca or "").casefold() or None,
            round(candidato.kcal_por_100, 1),
        )
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(candidato)
        if len(salida) >= limite:
            break
    return salida


def _candidato(producto: dict[str, Any]) -> CandidatoAlimento | None:
    nombre = _texto(producto.get("product_name"))
    if not nombre:
        return None
    n = producto.get("nutriments") or {}
    if not isinstance(n, dict):
        n = {}
    kcal = _numero(n.get("energy-kcal_100g"), _MAX_KCAL)
    if kcal is None:
        kj = _numero(n.get("energy-kj_100g"), _MAX_KCAL * KJ_POR_KCAL)
        kcal = None if kj is None else kj / KJ_POR_KCAL
    codigo = _texto(producto.get("code"))
    unidad = str(producto.get("product_quantity_unit") or "").strip().lower()
    return CandidatoAlimento(
        nombre=nombre[:120],
        marca=_marca(producto.get("brands")),
        unidad_base="ml" if unidad == "ml" else "g",
        kcal_por_100=kcal,
        proteina_g_por_100=_numero(n.get("proteins_100g"), _MAX_MACRO),
        grasa_g_por_100=_numero(n.get("fat_100g"), _MAX_MACRO),
        carbo_g_por_100=_numero(n.get("carbohydrates_100g"), _MAX_MACRO),
        codigo=codigo,
        url=URL_PRODUCTO.format(codigo=codigo) if codigo else None,
        **_extras(n),
    )


def _texto(valor: Any) -> str:
    """Acepta texto plano o un dict por idioma ({"es": ..., "main": ...})."""
    if isinstance(valor, dict):
        for idioma in ("es", "main", "en"):
            if valor.get(idioma):
                return str(valor[idioma]).strip()
        valor = next((v for v in valor.values() if v), "")
    return str(valor or "").strip()


def _marca(valor: Any) -> Optional[str]:
    if isinstance(valor, str):
        partes = valor.split(",")
    elif isinstance(valor, list):
        partes = [str(v) for v in valor]
    else:
        return None
    for parte in partes:
        # El buscador nuevo antepone el idioma: "xx:hacendado".
        limpia = parte.split(":", 1)[-1].strip()
        if limpia:
            return limpia[:120]
    return None


def _numero(valor: Any, maximo: float) -> Optional[float]:
    return _numero_base(valor, maximo)
