"""Búsqueda general en la web (Tavily) y lectura de los valores.

Para alimentos que no están en Open Food Facts ni en USDA (platos caseros,
preparaciones locales, productos de restaurante). Tavily devuelve fragmentos
de páginas y la app los lee en dos pasos:

1. Un lector sin IA (lector.py) que reconoce los formatos habituales.
2. Si hay proveedor de IA, el modelo lee los fragmentos que el lector no
   entendió.

Venga de donde venga, cada opción se verifica antes de mostrarla:

- Cada número debe aparecer literalmente en el fragmento de la página.
- Si los valores no son por 100 g/ml, la cantidad también debe estar en el
  texto; la conversión a 100 la hace la app, no el modelo.
- Si las kcal no cuadran con 4·P + 4·C + 9·G, la opción lleva un aviso.

Las opciones web se muestran siempre con la cita y el enlace, y nada se
guarda sin que el usuario lo elija. Solo requiere una API Key de Tavily
(gratis hasta 1000 consultas al mes); la IA es opcional y amplía lo que se
puede leer.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from app.core.catalogo import por_100
from app.search.base import (
    MAX_KCAL,
    MAX_MACRO,
    USER_AGENT,
    BusquedaError,
    CandidatoAlimento,
    json_de_respuesta,
    numero,
)
from app.search.lector import es_relevante, leer_valores

logger = logging.getLogger(__name__)

URL_TAVILY = "https://api.tavily.com/search"
SUFIJO_NUTRICION = (
    "información nutricional calorías proteínas grasas carbohidratos por 100 g"
)
_MAX_FRAGMENTO = 1500
# Texto completo de una página en la búsqueda profunda (≈ 5 000 tokens).
_MAX_TEXTO_COMPLETO = 20000
_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")
_INVISIBLES = re.compile("[​‌‍⁠﻿]")

_PROMPT = """Eres un extractor de datos. Debajo hay fragmentos de páginas web \
numerados. Extrae los valores nutricionales de "{consulta}".

Reglas:
- Copia los números EXACTAMENTE como aparecen en el fragmento. No calcules, \
no redondees, no conviertas, no completes con tu conocimiento.
- "cantidad" es la cantidad en gramos o mililitros a la que se refieren los \
valores, tal como aparece en el texto (por ejemplo 100, 30 o 250). Si el \
texto no la indica, usa null.
- Si un valor no aparece en el fragmento, usa null.
- "cita" es la frase literal del fragmento que contiene los valores.
- Solo incluye fragmentos que hablen de "{consulta}" (o un equivalente muy \
cercano). Como máximo una opción por fragmento.
- Responde directamente con el JSON. No expliques tu razonamiento.

Responde SOLO con JSON:
{{"opciones": [{{"fuente": <número del fragmento>, "nombre": "<nombre del \
alimento en español>", "cantidad": <número|null>, "unidad": "g"|"ml", \
"kcal": <número|null>, "proteina": <número|null>, "grasa": <número|null>, \
"carbohidratos": <número|null>, "cita": "<texto literal>"}}]}}

Fragmentos:
{fragmentos}"""


def buscar_en_web(
    consulta: str,
    *,
    api_key: Optional[str],
    proveedor: Any = None,
    limite: int = 4,
    timeout_s: float = 20.0,
    session: requests.Session | None = None,
) -> ListaWeb:
    """Busca en la web y lee los valores. La IA es opcional."""
    texto = " ".join((consulta or "").split())
    if not texto:
        raise BusquedaError("Escribe qué alimento quieres buscar.")
    if not (api_key or "").strip():
        raise BusquedaError(
            "Para buscar en la web pega tu API Key gratuita de Tavily en "
            "Ajustes → Búsqueda."
        )
    resultados = consultar_tavily(texto, api_key.strip(), timeout_s=timeout_s, session=session)
    if not resultados:
        return ListaWeb()
    leidos = extraer_valores(texto, resultados, proveedor)
    recortados = ListaWeb(leidos[:limite])
    recortados.avisos = leidos.avisos
    return recortados


def consultar_tavily(
    consulta: str,
    api_key: str,
    *,
    sufijo: str = SUFIJO_NUTRICION,
    profundo: bool = False,
    timeout_s: float = 20.0,
    session: requests.Session | None = None,
) -> list[dict[str, str]]:
    """Fragmentos de páginas (sin interpretar).

    ``sufijo`` orienta la búsqueda: por defecto, a la tabla nutricional del
    alimento; el agente lo cambia para preguntas generales o recetas.

    ``profundo`` (investigación del agente) usa la búsqueda avanzada de
    Tavily, que gasta 2 créditos en vez de 1, y trae además el texto completo
    de cada página en ``texto``.
    """
    sesion = session or requests.Session()
    consulta_final = f"{consulta} {sufijo}".strip()
    try:
        resp = sesion.post(
            URL_TAVILY,
            json={
                "query": consulta_final,
                "search_depth": "advanced" if profundo else "basic",
                "max_results": 6 if profundo else 5,
                "chunks_per_source": 3,
                "include_answer": False,
                "include_raw_content": "markdown" if profundo else False,
            },
            headers={
                "Authorization": f"Bearer {api_key}",
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
            },
            timeout=timeout_s,
        )
    except requests.RequestException as exc:
        logger.warning("Tavily no respondió: %s", exc)
        raise BusquedaError("La búsqueda web no respondió. Revisa tu conexión.") from exc
    if resp.status_code == 401:
        raise BusquedaError("Tavily rechazó la API Key. Revísala en Ajustes → Búsqueda.")
    if resp.status_code in (432, 433):
        raise BusquedaError(
            "Se agotaron las consultas web gratuitas de este mes en Tavily."
        )
    if resp.status_code == 429:
        raise BusquedaError("Demasiadas búsquedas web seguidas; espera un momento.")
    try:
        resp.raise_for_status()
        datos = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise BusquedaError(f"La búsqueda web devolvió un error: {exc}") from exc
    salida = []
    for r in datos.get("results") or []:
        if not isinstance(r, dict):
            continue
        # Sin caracteres invisibles (espacios de ancho cero, BOM): ensucian la
        # cita y pueden partir un número en dos.
        contenido = _INVISIBLES.sub("", str(r.get("content") or "")).strip()
        url = str(r.get("url") or "").strip()
        if contenido and url:
            pagina = {
                "url": url,
                "titulo": str(r.get("title") or "").strip(),
                "contenido": contenido[:_MAX_FRAGMENTO],
            }
            completo = _INVISIBLES.sub("", str(r.get("raw_content") or "")).strip()
            if profundo and completo:
                pagina["texto"] = completo[:_MAX_TEXTO_COMPLETO]
            salida.append(pagina)
    return salida


class ListaWeb(list):
    """Lista de candidatos con avisos de la lectura (p. ej., la IA falló)."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.avisos: list[str] = []


def extraer_valores(
    consulta: str, resultados: list[dict[str, str]], proveedor: Any = None
) -> ListaWeb:
    """Lee los valores de cada fragmento y verifica cada número.

    1. El lector determinista (lector.py) prueba con cada fragmento. No usa
       IA, así que funciona con cualquier modelo o sin ninguno.
    2. Si hay proveedor de IA, se le pasan solo los fragmentos que el lector
       no entendió, recortados a las frases con números para que la
       respuesta sea corta: los modelos de razonamiento agotan el límite de
       tokens pensando y no llegan a escribir el JSON.
    3. Si la IA falla, se devuelve lo que leyó el lector con un aviso.
    """
    salida = ListaWeb()
    relevantes = [
        (i, r)
        for i, r in enumerate(resultados, 1)
        if es_relevante(consulta, f"{r['titulo']} {r['contenido']}")
    ]
    por_indice: dict[int, CandidatoAlimento] = {}
    pendientes: list[tuple[int, dict[str, str]]] = []
    for i, r in relevantes:
        opcion = leer_valores(consulta, r["contenido"])
        candidato = _verificar(consulta, opcion, r) if opcion else None
        if candidato is not None:
            por_indice[i] = candidato
        else:
            pendientes.append((i, r))

    error_ia: Optional[str] = None
    if proveedor is not None and pendientes:
        try:
            por_indice.update(_extraer_con_ia(consulta, pendientes, proveedor))
        except BusquedaError as exc:
            error_ia = str(exc)

    # Un mismo sitio suele aparecer varias veces (p. ej., su página en español
    # y en inglés) con los mismos valores: se muestra una sola vez.
    vistos: set[tuple[Any, ...]] = set()
    for i in sorted(por_indice):
        c = por_indice[i]
        clave = (
            c.fuente,
            *(None if v is None else round(v, 1) for v in (
                c.kcal_por_100, c.proteina_g_por_100, c.grasa_g_por_100, c.carbo_g_por_100,
            )),
        )
        if clave not in vistos:
            vistos.add(clave)
            salida.append(c)
    if error_ia:
        if salida:
            salida.avisos.append(
                "Algunas páginas solo se podían leer con IA y el modelo no respondió "
                f"bien ({error_ia}); se muestran las que se leyeron sin IA."
            )
        else:
            raise BusquedaError(error_ia)
    return salida


def _resumir(texto: str, limite: int = 700) -> str:
    """Solo las frases con números: es donde están los valores."""
    frases = re.split(r"(?<=[.;!?])\s+|\s*\[\s*\.\.\.\s*\]\s*|\n+", texto)
    utiles = [f.strip() for f in frases if re.search(r"\d", f)]
    return " … ".join(utiles)[:limite]


def _extraer_con_ia(
    consulta: str, pendientes: list[tuple[int, dict[str, str]]], proveedor: Any
) -> dict[int, CandidatoAlimento]:
    resumidos = [(i, r, _resumir(r["contenido"])) for i, r in pendientes]
    resumidos = [(i, r, t) for i, r, t in resumidos if t]
    if not resumidos:
        return {}
    fragmentos = "\n\n".join(f"[{i}] {r['titulo']}\n{t}" for i, r, t in resumidos)
    try:
        crudo = proveedor.generate(
            _PROMPT.format(consulta=consulta, fragmentos=fragmentos),
            format_json=True,
            # num_predict lo entienden Ollama y el cliente compatible con OpenAI.
            options={"temperature": 0, "num_predict": 4096},
            timeout=120,
        )
    except Exception as exc:
        logger.warning("La IA no respondió al leer la web: %s", exc)
        raise BusquedaError(f"la IA no respondió: {exc}") from exc
    datos = json_de_respuesta(crudo, "opciones")
    if datos is None:
        logger.warning("La IA no devolvió JSON al leer la web: %r…", (crudo or "")[:300])
        raise BusquedaError(
            "el modelo no devolvió los datos en JSON. Pasa con los modelos de "
            "razonamiento, que gastan el límite de tokens pensando; para leer "
            "más páginas, elige otro modelo en Ajustes → Inteligencia artificial"
        )
    originales = {i: r for i, r, _ in resumidos}
    encontrados: dict[int, CandidatoAlimento] = {}
    opciones = datos.get("opciones")
    for opcion in opciones if isinstance(opciones, list) else []:
        if not isinstance(opcion, dict):
            continue
        try:
            indice = int(opcion.get("fuente"))
        except (TypeError, ValueError):
            continue
        if indice not in originales or indice in encontrados:
            continue
        # Se verifica contra el texto completo, no contra el resumen.
        candidato = _verificar(consulta, opcion, originales[indice])
        if candidato is not None:
            encontrados[indice] = candidato
    return encontrados


def aparece(valor: float, texto: str) -> bool:
    """True si el número está escrito en el texto (acepta coma o punto decimal)."""
    for token in _NUMERO.findall(texto):
        try:
            if abs(float(token.replace(",", ".")) - valor) < 1e-6:
                return True
        except ValueError:
            continue
    return False


def _verificar(
    consulta: str, opcion: dict[str, Any], resultado: dict[str, str]
) -> CandidatoAlimento | None:
    texto = resultado["contenido"]
    avisos: list[str] = []

    kcal = numero(opcion.get("kcal"), 100000)
    if kcal is None or not aparece(kcal, texto):
        return None  # sin kcal verificables la opción no sirve

    cantidad = numero(opcion.get("cantidad"), 10000)
    if cantidad is None or cantidad == 0:
        cantidad = 100.0
        avisos.append("La página no indica la cantidad; se asumió que es por 100 g.")
    elif not aparece(cantidad, texto):
        return None  # no se puede convertir a 100 sin una cantidad verificable

    macros: dict[str, Optional[float]] = {}
    for campo, etiqueta in (
        ("proteina", "proteína"),
        ("grasa", "grasa"),
        ("carbohidratos", "carbohidratos"),
    ):
        v = numero(opcion.get(campo), 100000)
        if v is not None and not aparece(v, texto):
            avisos.append(f"Se descartó la {etiqueta}: el número no está en la página.")
            v = None
        macros[campo] = v

    kcal_100 = numero(por_100(kcal, cantidad), MAX_KCAL)
    if kcal_100 is None:
        return None
    p, g, c = (
        numero(por_100(macros["proteina"], cantidad), MAX_MACRO),
        numero(por_100(macros["grasa"], cantidad), MAX_MACRO),
        numero(por_100(macros["carbohidratos"], cantidad), MAX_MACRO),
    )
    if None not in (p, g, c):
        estimado = 4 * p + 4 * c + 9 * g
        if abs(estimado - kcal_100) > max(20.0, 0.2 * kcal_100):
            avisos.append(
                "Las kcal no cuadran con proteína, grasa y carbohidratos; "
                "revisa la fuente."
            )

    cita = " ".join(str(opcion.get("cita") or "").split())
    if not cita or cita.casefold() not in " ".join(texto.split()).casefold():
        cita = _contexto(texto, kcal)

    unidad = "ml" if str(opcion.get("unidad") or "").lower() == "ml" else "g"
    nombre = " ".join(str(opcion.get("nombre") or "").split())[:120] or consulta
    host = urlparse(resultado["url"]).hostname or "web"
    return CandidatoAlimento(
        nombre=nombre,
        marca=None,
        unidad_base=unidad,
        kcal_por_100=kcal_100,
        proteina_g_por_100=p,
        grasa_g_por_100=g,
        carbo_g_por_100=c,
        codigo=None,
        url=resultado["url"],
        fuente=host.removeprefix("www."),
        nombre_es=nombre,
        confianza="web",
        evidencia=cita[:300],
        avisos=avisos,
    )


def _contexto(texto: str, valor: float, margen: int = 140) -> str:
    """Fragmento alrededor del primer número que coincide con ``valor``."""
    for m in _NUMERO.finditer(texto):
        try:
            if abs(float(m.group().replace(",", ".")) - valor) < 1e-6:
                ini, fin = max(0, m.start() - margen), min(len(texto), m.end() + margen)
                return " ".join(texto[ini:fin].split())
        except ValueError:
            continue
    return " ".join(texto[: margen * 2].split())
