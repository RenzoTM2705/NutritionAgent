"""Motor de investigación: buscar, puntuar, redactar y comprobar.

    pregunta → enrutador → literatura y web en paralelo → evidencia → IA → citas

La IA solo propone consultas (modo profundo) y redacta. Python decide dónde se
busca, qué fuentes entran y si cada cifra está en la fuente que se cita. El
resultado es texto: nunca ejecuta operaciones.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Callable, Mapping, Optional

from app.core.texto import normalizar, raices
from app.prompts import cargar_prompt
from app.research import europepmc, pubmed
from app.research.citas import (
    CITA,
    quitar_citas_falsas,
    quitar_frases,
    renumerar,
    revisar,
    separar_citas,
)
from app.research.enrutador import Modo, Ruta, elegir_ruta, es_ciencia
from app.research.evidencia import TIPOS, Evidencia, cobertura, desde_web, puntuar, sin_duplicados
from app.research.lectura import delimitar, generar, generar_leyendo
from app.research.literatura import GENERICAS, terminos
from app.search.base import BusquedaError
from app.search.web import consultar_tavily

logger = logging.getLogger(__name__)

BuscarWeb = Callable[..., list[dict[str, str]]]
BuscarLiteratura = Callable[..., list[Evidencia]]
LITERATURA: dict[str, BuscarLiteratura] = {"Europe PMC": europepmc.buscar, "PubMed": pubmed.buscar}

SUFIJO_PREGUNTA = "nutrición alimentación evidencia"
SUFIJO_GUIA = "recomendaciones oficiales guía OMS"
_MAX_RESPUESTA = 4000
_SIN_EVIDENCIA = "No hay evidencia suficiente para responder con seguridad."

_PROMPT = cargar_prompt("responder_con_fuentes")
_PLAN = cargar_prompt("planificar_busqueda")
_CORREGIR = cargar_prompt("corregir_cifras")


def investigar(
    pregunta: str,
    *,
    api_key: Optional[str],
    proveedor: Any,
    buscar: BuscarWeb = consultar_tavily,
    consulta_en: Optional[str] = None,
    tema: str = "nutricion",
    modo: Modo = "auto",
    literatura: Optional[Mapping[str, BuscarLiteratura]] = None,
    cache: Any = None,
) -> dict[str, Any]:
    """Responde una pregunta con fuentes citadas y comprobadas.

    ``literatura`` son los buscadores médicos ({} para no usarlos). Devuelve
    respuesta, fuentes, avisos, modo y evidencia_suficiente. Lanza
    BusquedaError si no hay dónde buscar, ninguna fuente responde o falla la IA.
    """
    texto = " ".join((pregunta or "").split())
    if not texto:
        raise BusquedaError("Escribe qué quieres saber.")
    if proveedor is None:
        raise BusquedaError("Para investigar hace falta un proveedor de IA activo.")
    literatura = LITERATURA if literatura is None else literatura
    clave = (api_key or "").strip()
    ruta = elegir_ruta(texto, tema=tema, modo=modo, hay_web=bool(clave), hay_literatura=bool(literatura))
    if not ruta.literatura and not ruta.web:
        raise BusquedaError(
            "Para investigar en internet pega tu API Key gratuita de Tavily en "
            "Configuración → Búsqueda, o activa ahí la literatura médica."
        )

    avisos: list[str] = []
    consultas = _consultas(texto, consulta_en, ruta, modo, tema, proveedor)
    encontradas = _recuperar(consultas, clave, ruta, buscar, literatura, cache, avisos)
    fuentes = _elegir(encontradas, texto, consultas["literatura"], ruta.fuentes)
    base = {"modo": modo, "avisos": avisos}
    if not fuentes:
        return {
            "respuesta": f"No encontré fuentes que respondan «{texto}». Prueba a formularlo de otra forma.",
            "fuentes": [],
            "evidencia_suficiente": False,
            **base,
        }

    prompt = _PROMPT.format(
        pregunta=texto,
        fragmentos="\n\n".join(
            delimitar(n, _cabecera(e), _pasaje(e)) for n, e in enumerate(fuentes, 1)
        ),
    )
    # Solo hace falta abrir las páginas que la búsqueda no trajo completas.
    incompletas = {n: e.url for n, e in enumerate(fuentes, 1) if not e.completa}
    datos = generar_leyendo(proveedor, prompt, "respuesta", incompletas, avisos)
    respuesta = _normalizar(datos, len(fuentes))
    if not respuesta:
        raise BusquedaError("El modelo no redactó ninguna respuesta.")
    suficiente = datos.get("evidencia_suficiente") is not False

    # El año va en la cabecera que lee el modelo: también es un dato de la fuente.
    textos = [f"{e.titulo}\n{e.anio or ''}\n{e.resumen or ''}\n{e.texto}" for e in fuentes]
    revision = revisar(respuesta, textos)
    if modo == "profundo" and not revision.limpia:
        respuesta, revision = _corregir(proveedor, prompt, respuesta, revision, textos)
    if revision.inventadas:
        respuesta, quitadas = _sin_inventadas(respuesta, revision.inventadas)
        lista = ", ".join(revision.inventadas[:6])
        avisos.append(
            f"Se quitaron frases con cifras que no están en ninguna fuente consultada: {lista}."
            if quitadas
            else f"Estas cifras no aparecen en las fuentes consultadas; tómalas con cautela: {lista}."
        )
        revision = revisar(respuesta, textos)
    if revision.mal_citadas:
        avisos.append(
            "Estas cifras no están en la fuente que cita su frase, aunque sí en otra de las "
            f"consultadas: {', '.join(revision.mal_citadas[:6])}."
        )

    if not suficiente and "evidencia" not in normalizar(respuesta):
        respuesta = f"{_SIN_EVIDENCIA} {respuesta}"
    if CITA.search(respuesta):
        # Solo se enlazan las fuentes que sostienen alguna frase.
        respuesta, usadas = renumerar(respuesta)
        fuentes = [fuentes[n - 1] for n in usadas]
        if suficiente and es_ciencia(texto, tema) and all(e.nivel == "limitada" for e in fuentes):
            avisos.append("Evidencia limitada: no se citan guías, revisiones ni ensayos clínicos.")
    elif not suficiente:
        # Enlazar páginas que no tratan la pregunta solo confundiría.
        fuentes = []
    else:
        avisos.append("La respuesta no cita ninguna fuente concreta; contrástala con los enlaces.")
    return {
        "respuesta": respuesta,
        "fuentes": [e.ficha(n) for n, e in enumerate(fuentes, 1)],
        "evidencia_suficiente": suficiente,
        **base,
    }


# --- consultas ---
def _consultas(
    pregunta: str, consulta_en: Optional[str], ruta: Ruta, modo: Modo, tema: str, proveedor: Any
) -> dict[str, list[Any]]:
    """{"literatura": [consulta…], "web": [(consulta, sufijo)…]} dentro del límite."""
    en = " ".join((consulta_en or "").split())
    # Sin traducción se prueba en español: hay artículos con título original.
    literatura = [en or " ".join(sorted(raices(pregunta), key=len, reverse=True)[:3])]
    web = [(pregunta, SUFIJO_PREGUNTA)]
    if modo == "profundo":
        plan = _planificar(pregunta, en, proveedor)
        literatura += plan["consultas_en"]
        web += [(pregunta, SUFIJO_GUIA), *((c, "") for c in plan["consultas_es"])]
    elif ruta.literatura and es_ciencia(pregunta, tema):
        web = [(pregunta, SUFIJO_GUIA)]
    literatura = list(dict.fromkeys(c for c in literatura if c)) if ruta.literatura else []
    if not ruta.web:
        return {"literatura": literatura[: ruta.consultas], "web": []}
    mitad = max(1, ruta.consultas // 2)
    return {"literatura": literatura[:mitad], "web": list(dict.fromkeys(web))[:mitad]}


def _planificar(pregunta: str, consulta_en: str, proveedor: Any) -> dict[str, list[str]]:
    try:
        datos = generar(
            proveedor, _PLAN.format(pregunta=pregunta, consulta_en=consulta_en or "ninguna"), "consultas_en"
        )
    except BusquedaError as exc:
        logger.warning("Sin plan de búsqueda; se usa la consulta original: %s", exc)
        datos = {}

    def lista(campo: str, n: int) -> list[str]:
        crudo = datos.get(campo)
        return [" ".join(c.split())[:120] for c in (crudo if isinstance(crudo, list) else [])
                if isinstance(c, str) and c.strip()][:n]

    return {"consultas_en": lista("consultas_en", 2), "consultas_es": lista("consultas_es", 1)}


# --- recuperación ---
def _recuperar(
    consultas: dict[str, list[Any]],
    clave: str,
    ruta: Ruta,
    buscar: BuscarWeb,
    literatura: Mapping[str, BuscarLiteratura],
    cache: Any,
    avisos: list[str],
) -> list[Evidencia]:
    """Todas las búsquedas a la vez. Si una fuente cae, responden las demás."""

    def medica(nombre: str, consulta: str) -> list[Evidencia]:
        guardado = cache.leer("literatura", nombre, consulta) if cache else None
        if guardado is not None:
            return [Evidencia(**d) for d in guardado]
        halladas = literatura[nombre](consulta, limite=6)
        if cache:
            cache.guardar("literatura", nombre, consulta, valor=[e.a_dict() for e in halladas])
        return halladas

    def en_web(consulta: str, sufijo: str) -> list[Evidencia]:
        paginas = cache.leer("web", consulta, sufijo) if cache else None
        if paginas is None:
            paginas = buscar(consulta, clave, sufijo=sufijo, profundo=True)
            if cache:
                cache.guardar("web", consulta, sufijo, valor=paginas)
        return desde_web(paginas)

    tareas: list[tuple[str, Callable[..., list[Evidencia]], tuple[str, ...]]] = [
        (nombre, medica, (nombre, c)) for c in consultas["literatura"] for nombre in literatura
    ] + [("la web", en_web, par) for par in consultas["web"]]

    limite = time.monotonic() + ruta.segundos
    ejecutor = ThreadPoolExecutor(max_workers=6)
    futuros = [(nombre, ejecutor.submit(f, *args)) for nombre, f, args in tareas]
    wait([f for _, f in futuros], timeout=max(0.0, limite - time.monotonic()))
    ejecutor.shutdown(wait=False, cancel_futures=True)

    salida: list[Evidencia] = []
    errores: dict[str, str] = {}
    respondieron: set[str] = set()
    for nombre, futuro in futuros:
        if not futuro.done() or futuro.cancelled():
            errores[nombre] = f"{nombre} tardó demasiado."
            continue
        try:
            salida += futuro.result()
            respondieron.add(nombre)
        except BusquedaError as exc:
            errores[nombre] = str(exc)
        except Exception as exc:  # un formato inesperado no debe tumbar al resto
            logger.warning("Fallo al buscar en %s", nombre, exc_info=True)
            errores[nombre] = f"{nombre} falló ({type(exc).__name__})."
    if not respondieron:
        raise BusquedaError(" ".join(dict.fromkeys(errores.values())))
    caidas = {n: e for n, e in errores.items() if n not in respondieron}
    if caidas:
        avisos.append("Respuesta con fuentes parciales. " + " ".join(caidas.values()))
    return salida


def _elegir(
    fuentes: list[Evidencia], pregunta: str, consultas_en: list[str], maximo: int
) -> list[Evidencia]:
    """Las mejores fuentes, dejando sitio a la web si también aporta."""
    ingles = [t for t in terminos(" ".join(consultas_en[:1])) if t not in GENERICAS]
    espanol = sorted(raices(pregunta))
    unicas = sin_duplicados(fuentes)
    puesto: dict[str, int] = {}
    for e in unicas:
        # Cada fuente se mide en el idioma en que mejor encaja.
        mejor = max((t for t in (ingles, espanol) if t), key=lambda t: cobertura(t, f"{e.titulo} {e.texto[:6000]}"),
                    default=[])
        puntuar(e, mejor)
        # A igualdad, manda el orden de relevancia de cada buscador.
        puesto[e.origen] = puesto.get(e.origen, -1) + 1
        e.puntos -= puesto[e.origen]
    # El título debe tratar el tema: el resumen de una guía de neumonía también
    # dice «protein» y «strength», y por ser guía puntuaría alto.
    if ingles:
        unicas = [
            e for e in unicas
            if e.origen == "web" or cobertura(ingles, e.titulo) > 0
        ]
    unicas.sort(key=lambda e: e.puntos, reverse=True)
    web = [e for e in unicas if e.origen == "web"]
    medicas = [e for e in unicas if e.origen != "web"]
    if web and medicas:
        reservadas = web[: max(1, maximo * 2 // 5)]
        elegidas = medicas[: maximo - len(reservadas)] + reservadas
        elegidas += [e for e in unicas if e not in elegidas][: maximo - len(elegidas)]
        return sorted(elegidas, key=lambda e: e.puntos, reverse=True)
    return unicas[:maximo]


# --- redacción ---
def _cabecera(e: Evidencia) -> str:
    detalles = [TIPOS[e.tipo][0], *(["en animales o laboratorio"] if e.animales else []),
                *([str(e.anio)] if e.anio else [])]
    return f"{e.titulo or e.host} ({', '.join(detalles)})"


def _pasaje(e: Evidencia, limite: int = 3500) -> str:
    """Resumen completo del artículo, o lo más pertinente de la página."""
    if len(e.texto) <= limite or not e.resumen:
        return e.texto[:limite]
    return f"{e.resumen}\n[…]\n{e.texto[: limite - len(e.resumen)]}"


def _normalizar(datos: dict[str, Any], total: int) -> str:
    respuesta = str(datos.get("respuesta") or "").strip()[:_MAX_RESPUESTA]
    return quitar_citas_falsas(separar_citas(respuesta), total).strip()


def _sin_inventadas(respuesta: str, cifras: list[str]) -> tuple[str, bool]:
    limpia = quitar_frases(respuesta, cifras)
    return limpia, limpia != respuesta


def _corregir(proveedor: Any, prompt: str, respuesta: str, revision: Any, textos: list[str]):
    """Una segunda oportunidad para el modelo; se acepta solo si mejora."""
    malas = revision.inventadas + revision.mal_citadas
    try:
        datos = generar(
            proveedor,
            prompt + "\n\n" + _CORREGIR.format(respuesta=respuesta, cifras=", ".join(malas[:12])),
            "respuesta",
        )
    except BusquedaError:
        return respuesta, revision
    nueva = _normalizar(datos, len(textos))
    otra = revisar(nueva, textos)
    if CITA.search(nueva) and len(otra.inventadas) + len(otra.mal_citadas) < len(malas):
        return nueva, otra
    return respuesta, revision
