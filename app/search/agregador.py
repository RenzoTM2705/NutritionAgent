"""Búsqueda combinada en varias fuentes.

Orden de confianza:
1. USDA FoodData Central (genéricos) y Open Food Facts (productos), en
   paralelo. Son bases de datos estructuradas: los valores no pasan por la IA.
2. La web (Tavily + lector sin IA y, si hay proveedor, la IA para lo que el
   lector no entienda; todo verificado), solo si el usuario la pide
   expresamente y tiene su clave de Tavily. Consume la cuota del usuario,
   así que nunca se lanza sola.

Si una fuente falla, las demás siguen y el fallo se informa como aviso.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.search.base import BusquedaError, CandidatoAlimento
from app.search.openfoodfacts import (
    buscar_en_open_food_facts,
    buscar_por_codigo,
    es_codigo_barras,
)
from app.search.traduccion import traducir_a_ingles
from app.search.usda import buscar_en_usda
from app.search.web import buscar_en_web

logger = logging.getLogger(__name__)

_MAX_CANDIDATOS = 12
_TTL_CACHE_S = 600.0


@dataclass
class OpcionesBusqueda:
    open_food_facts: bool = True
    usda: bool = True
    web: bool = True
    # Europe PMC y PubMed: solo para investigar preguntas, no para alimentos.
    literatura: bool = True


@dataclass
class ResultadoBusqueda:
    consulta: str
    candidatos: list[CandidatoAlimento] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    web_disponible: bool = False
    web_usada: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "consulta": self.consulta,
            "candidatos": [c.to_dict() for c in self.candidatos],
            "avisos": list(self.avisos),
            "web_disponible": self.web_disponible,
            "web_usada": self.web_usada,
        }


def _sin_clave(_servicio: str) -> Optional[str]:
    return None


class BuscadorAlimentos:
    """Punto único de búsqueda que usan el asistente, la API y la CLI."""

    def __init__(
        self,
        *,
        proveedor: Any = None,
        opciones: Callable[[], OpcionesBusqueda] | None = None,
        clave: Callable[[str], Optional[str]] = _sin_clave,
        off: Callable[..., list[CandidatoAlimento]] = buscar_en_open_food_facts,
        usda: Callable[..., list[CandidatoAlimento]] = buscar_en_usda,
        web: Callable[..., list[CandidatoAlimento]] = buscar_en_web,
        traducir: Callable[[str, Any], Optional[str]] = traducir_a_ingles,
        codigo: Callable[..., list[CandidatoAlimento]] = buscar_por_codigo,
    ) -> None:
        self._proveedor = proveedor
        self._opciones = opciones or OpcionesBusqueda
        self._clave = clave
        self._off = off
        self._usda = usda
        self._web = web
        self._traducir = traducir
        self._codigo = codigo
        self._cache: dict[tuple[str, bool], tuple[float, ResultadoBusqueda]] = {}

    def web_disponible(self) -> bool:
        # La IA no es obligatoria: el lector sin IA entiende los formatos
        # habituales; con IA se leen además las páginas menos estructuradas.
        return bool(self._opciones().web and self._clave("tavily"))

    def fuentes_activas(self) -> bool:
        """Si hay alguna base de alimentos activa, sin contar la web."""
        opciones = self._opciones()
        return bool(opciones.usda or opciones.open_food_facts)

    def literatura_activa(self) -> bool:
        return self._opciones().literatura

    def clave(self, servicio: str) -> Optional[str]:
        """API Key de un servicio de búsqueda (None si no está configurada)."""
        return self._clave(servicio)

    def web_con_ia(self) -> bool:
        return self._proveedor is not None

    def motivo_web_no_disponible(self) -> Optional[str]:
        if not self._opciones().web:
            return "La búsqueda web está desactivada en Ajustes → Búsqueda."
        if not self._clave("tavily"):
            return (
                "Para buscar en la web pega tu API Key gratuita de Tavily en "
                "Ajustes → Búsqueda."
            )
        return None

    def buscar(
        self,
        consulta: str,
        *,
        consulta_en: Optional[str] = None,
        web: bool = False,
    ) -> ResultadoBusqueda:
        texto = " ".join((consulta or "").split())
        if not texto:
            raise BusquedaError("Escribe qué alimento quieres buscar.")
        opciones = self._opciones()
        if es_codigo_barras(texto):
            return self._buscar_codigo(texto, opciones)
        # Con la web como única fuente activa no hace falta pedirla aparte:
        # se busca en ella directamente.
        if opciones.web and not opciones.usda and not opciones.open_food_facts:
            web = True
        clave_cache = (texto.casefold(), bool(web))
        guardado = self._cache.get(clave_cache)
        if guardado and time.monotonic() - guardado[0] < _TTL_CACHE_S:
            return guardado[1]

        resultado = ResultadoBusqueda(consulta=texto, web_disponible=self.web_disponible())
        tareas: dict[str, Callable[[], list[CandidatoAlimento]]] = {}

        # «Buscar también en la web» tras una búsqueda normal: se reutilizan
        # los resultados de USDA y Open Food Facts y solo se consulta la web.
        previo = self._cache.get((texto.casefold(), False)) if web else None
        if previo and time.monotonic() - previo[0] < _TTL_CACHE_S:
            por_fuente_previa: dict[str, list[CandidatoAlimento]] = {}
            for c in previo[1].candidatos:
                fuente = "USDA" if c.fuente.startswith("USDA") else "Open Food Facts"
                por_fuente_previa.setdefault(fuente, []).append(c)
        else:
            por_fuente_previa = {}

        if opciones.usda and not por_fuente_previa:
            en = (consulta_en or "").strip() or self._traducir(texto, self._proveedor)
            if en:
                nombre_es = texto[:1].upper() + texto[1:]
                tareas["USDA"] = lambda: self._usda(
                    en, api_key=self._clave("usda"), nombre_es=nombre_es
                )
            else:
                resultado.avisos.append(
                    f"USDA se omitió: no se pudo traducir «{texto}» al inglés. "
                    "Escríbelo en inglés o activa un proveedor de IA."
                )
        if opciones.open_food_facts and not por_fuente_previa:
            tareas["Open Food Facts"] = lambda: self._off(texto)
        if web:
            motivo = self.motivo_web_no_disponible()
            if motivo:
                resultado.avisos.append(motivo)
            else:
                resultado.web_usada = True
                tareas["Web"] = lambda: self._web(
                    texto, api_key=self._clave("tavily"), proveedor=self._proveedor
                )
        if not tareas:
            if por_fuente_previa:  # web pedida pero no disponible
                resultado.candidatos = _intercalar(
                    [por_fuente_previa.get(n, []) for n in ("USDA", "Open Food Facts")]
                )
                return resultado
            if resultado.avisos:
                raise BusquedaError(" ".join(resultado.avisos))
            raise BusquedaError("Activa al menos una fuente en Ajustes → Búsqueda.")

        por_fuente: dict[str, list[CandidatoAlimento]] = dict(por_fuente_previa)
        fallos = 0
        with ThreadPoolExecutor(max_workers=len(tareas)) as pool:
            futuros = {nombre: pool.submit(fn) for nombre, fn in tareas.items()}
            for nombre, futuro in futuros.items():
                try:
                    por_fuente[nombre] = futuro.result()
                    # La web avisa, p. ej., si la IA no pudo leer algunas páginas.
                    resultado.avisos.extend(getattr(por_fuente[nombre], "avisos", []))
                except BusquedaError as exc:
                    fallos += 1
                    resultado.avisos.append(str(exc))
                except Exception as exc:  # una fuente rota no tumba las demás
                    fallos += 1
                    logger.exception("Fallo inesperado en la fuente %s", nombre)
                    resultado.avisos.append(f"{nombre} falló: {exc}")

        # Lo pedido expresamente (web) primero; luego genéricos y productos
        # intercalados para que se vean ambas fuentes.
        orden = (["Web"] if resultado.web_usada else []) + ["USDA", "Open Food Facts"]
        resultado.candidatos = _intercalar([por_fuente.get(n, []) for n in orden])
        if not resultado.candidatos and fallos == len(tareas):
            raise BusquedaError(" ".join(resultado.avisos))
        if fallos == 0:
            self._cache[clave_cache] = (time.monotonic(), resultado)
        return resultado

    def _buscar_codigo(self, codigo: str, opciones: OpcionesBusqueda) -> ResultadoBusqueda:
        """Un código de barras identifica un producto: solo Open Food Facts."""
        if not opciones.open_food_facts:
            raise BusquedaError(
                "Para buscar por código de barras activa Open Food Facts en "
                "Ajustes → Búsqueda."
            )
        clave_cache = (codigo.casefold(), False)
        guardado = self._cache.get(clave_cache)
        if guardado and time.monotonic() - guardado[0] < _TTL_CACHE_S:
            return guardado[1]
        # web_usada evita ofrecer la web: buscar allí un número no sirve.
        resultado = ResultadoBusqueda(
            consulta=codigo, candidatos=self._codigo(codigo), web_usada=True
        )
        if not resultado.candidatos:
            resultado.avisos.append(
                "Open Food Facts no tiene ese código. Busca el producto por su nombre "
                "o copia los valores de la etiqueta."
            )
        self._cache[clave_cache] = (time.monotonic(), resultado)
        return resultado


def _intercalar(listas: list[list[CandidatoAlimento]]) -> list[CandidatoAlimento]:
    """Toma uno de cada fuente por turnos, respetando el orden de las listas."""
    salida: list[CandidatoAlimento] = []
    indice = 0
    while len(salida) < _MAX_CANDIDATOS and any(indice < len(lst) for lst in listas):
        for lst in listas:
            if indice < len(lst):
                salida.append(lst[indice])
                if len(salida) >= _MAX_CANDIDATOS:
                    break
        indice += 1
    return salida
