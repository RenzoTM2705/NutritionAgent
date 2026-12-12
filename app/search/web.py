"""Búsqueda general en la web (Tavily) y extracción de valores con IA.

Para alimentos que no están en Open Food Facts ni en USDA (platos caseros,
preparaciones locales, productos de restaurante). Tavily devuelve fragmentos
de páginas; el proveedor de IA los lee y propone valores, pero la app los
verifica antes de mostrarlos:

1. Cada número debe aparecer literalmente en el fragmento de la página. Si
   el modelo devuelve un valor que no está en el texto, se descarta.
2. Si los valores no son por 100 g/ml, la cantidad también debe estar en el
   texto; la conversión a 100 la hace la app, no el modelo.
3. Si las kcal no cuadran con 4·P + 4·C + 9·G, la opción lleva un aviso.

Las opciones web se muestran siempre con la cita y el enlace, y nada se
guarda sin que el usuario lo elija. Requiere una API Key de Tavily (gratis
hasta 1000 consultas al mes) y un proveedor de IA activo.
"""

from __future__ import annotations

import json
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
    numero,
)

logger = logging.getLogger(__name__)

URL_TAVILY = "https://api.tavily.com/search"
_MAX_FRAGMENTO = 1500
_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")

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
    proveedor: Any,
    limite: int = 4,
    timeout_s: float = 20.0,
    session: requests.Session | None = None,
) -> list[CandidatoAlimento]:
    texto = " ".join((consulta or "").split())
    if not texto:
        raise BusquedaError("Escribe qué alimento quieres buscar.")
    if not (api_key or "").strip():
        raise BusquedaError(
            "Para buscar en la web pega tu API Key gratuita de Tavily en "
            "Ajustes → Búsqueda."
        )
    if proveedor is None:
        raise BusquedaError(
            "Para leer páginas web hace falta un proveedor de IA activo "
            "(Ajustes → Inteligencia artificial)."
        )
    resultados = consultar_tavily(texto, api_key.strip(), timeout_s=timeout_s, session=session)
    if not resultados:
        return []
    return extraer_valores(texto, resultados, proveedor)[:limite]


def consultar_tavily(
    consulta: str,
    api_key: str,
    *,
    timeout_s: float = 20.0,
    session: requests.Session | None = None,
) -> list[dict[str, str]]:
    """Fragmentos de páginas sobre el alimento (sin interpretar)."""
    sesion = session or requests.Session()
    try:
        resp = sesion.post(
            URL_TAVILY,
            json={
                "query": f"{consulta} información nutricional calorías proteínas "
                "grasas carbohidratos por 100 g",
                "search_depth": "basic",
                "max_results": 5,
                "chunks_per_source": 3,
                "include_answer": False,
                "include_raw_content": False,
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
        contenido = str(r.get("content") or "").strip()
        url = str(r.get("url") or "").strip()
        if contenido and url:
            salida.append(
                {
                    "url": url,
                    "titulo": str(r.get("title") or "").strip(),
                    "contenido": contenido[:_MAX_FRAGMENTO],
                }
            )
    return salida


def extraer_valores(
    consulta: str, resultados: list[dict[str, str]], proveedor: Any
) -> list[CandidatoAlimento]:
    """Pide al modelo los valores de cada fragmento y verifica cada número."""
    fragmentos = "\n\n".join(
        f"[{i}] {r['titulo']}\n{r['contenido']}" for i, r in enumerate(resultados, 1)
    )
    try:
        crudo = proveedor.generate(
            _PROMPT.format(consulta=consulta, fragmentos=fragmentos),
            format_json=True,
            options={"temperature": 0},
            timeout=120,
        )
        opciones = json.loads(crudo).get("opciones") or []
    except Exception as exc:
        logger.warning("No se pudieron extraer valores de la web: %s", exc)
        raise BusquedaError(
            "El modelo de IA no pudo leer las páginas encontradas. Prueba otra vez "
            "o usa otro modelo."
        ) from exc

    candidatos: list[CandidatoAlimento] = []
    usados: set[int] = set()
    for opcion in opciones if isinstance(opciones, list) else []:
        if not isinstance(opcion, dict):
            continue
        try:
            indice = int(opcion.get("fuente"))
        except (TypeError, ValueError):
            continue
        if not 1 <= indice <= len(resultados) or indice in usados:
            continue
        candidato = _verificar(consulta, opcion, resultados[indice - 1])
        if candidato is not None:
            usados.add(indice)
            candidatos.append(candidato)
    return candidatos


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
