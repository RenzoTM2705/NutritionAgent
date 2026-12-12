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
from dataclasses import asdict, dataclass
from typing import Any, Optional

import requests

from app import __version__

logger = logging.getLogger(__name__)

URL_BUSCADOR = "https://search.openfoodfacts.org/search"
URL_CLASICA = "https://world.openfoodfacts.org/cgi/search.pl"
URL_PRODUCTO = "https://world.openfoodfacts.org/product/{codigo}"
USER_AGENT = f"NutricionAgent/{__version__} (app de escritorio)"
CAMPOS = "code,product_name,brands,nutriments,product_quantity_unit"
KJ_POR_KCAL = 4.184

# Mismos límites que app/models/domain.py: un valor fuera de rango es un
# error de la base de datos y se descarta en lugar de romper el guardado.
_MAX_KCAL = 2000.0
_MAX_MACRO = 200.0


class BusquedaError(Exception):
    """No se pudo consultar la fuente externa."""


@dataclass
class CandidatoAlimento:
    nombre: str
    marca: Optional[str]
    unidad_base: str  # "g" o "ml"
    kcal_por_100: Optional[float]
    proteina_g_por_100: Optional[float]
    grasa_g_por_100: Optional[float]
    carbo_g_por_100: Optional[float]
    codigo: Optional[str]
    url: Optional[str]
    fuente: str = "Open Food Facts"

    def notas(self) -> str:
        """Texto para el campo notas: de dónde salieron los valores."""
        partes = []
        if self.marca:
            partes.append(f"Marca: {self.marca}.")
        origen = f"Valores de {self.fuente}"
        if self.codigo:
            origen += f" (código {self.codigo})"
        partes.append(origen + ".")
        return " ".join(partes)

    def to_dict(self) -> dict[str, Any]:
        datos = asdict(self)
        datos["notas"] = self.notas()
        return datos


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
    if valor is None or isinstance(valor, bool):
        return None
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return None
    if n != n or n < 0 or n > maximo:  # NaN o fuera de rango
        return None
    return n
