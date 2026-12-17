"""Investigación en la web para el agente: preguntas y recetas.

Usa la misma búsqueda que los alimentos (Tavily) con otro enfoque, y pasa
los fragmentos al proveedor de IA para que redacte o extraiga. Igual que en
web.py, lo que se muestra se contrasta con el texto de las páginas:

- En las respuestas, cada cita [n] debe ser una fuente real y las cifras que
  no aparezcan en ninguna página se señalan con un aviso.
- En las recetas, las cantidades y las porciones solo se aceptan si están
  escritas en la página; si no, quedan sin indicar.

Nada se guarda aquí: la receta vuelve como propuesta y el usuario decide.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from app.search.base import BusquedaError, json_de_respuesta, numero
from app.search.web import aparece, consultar_tavily

logger = logging.getLogger(__name__)

Buscar = Callable[..., list[dict[str, str]]]

SUFIJO_PREGUNTA = "nutrición alimentación evidencia"
SUFIJO_RECETA = "receta ingredientes cantidades gramos porciones"
_MAX_FUENTES = 5
_MAX_RESPUESTA = 4000
_CITA = re.compile(r"\[(\d{1,2})\]")
_CITA_AGRUPADA = re.compile(r"\[(\d{1,2}(?:\s*[,;–-]\s*\d{1,2})+)\]")
_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")

_PROMPT_PREGUNTA = """Eres el asistente de nutrición de NutritionAgent. \
Responde en español a la pregunta usando SOLO la información de los \
fragmentos numerados de páginas web.

Reglas:
- Cita la fuente de cada afirmación con su número entre corchetes: [1], [2].
- Copia las cifras tal como aparecen en los fragmentos. No inventes datos ni \
completes con tu conocimiento.
- Si los fragmentos no responden la pregunta, dilo con claridad.
- Responde a fondo pero sin relleno: 4 a 8 frases o una lista, con las \
cifras, matices y diferencias entre fuentes que encuentres. Sin diagnósticos \
médicos; si la pregunta lo requiere, recomienda consultar a un profesional.
- Responde directamente con el JSON. No expliques tu razonamiento.

Responde SOLO con JSON: {{"respuesta": "<texto con citas [n]>"}}

Pregunta: {pregunta}

Fragmentos:
{fragmentos}"""

_LEER_PAGINAS = """Antes de responder, abre y lee completas estas páginas \
con la herramienta de contexto de URL (los fragmentos de abajo son solo un \
anticipo; usa el texto completo de cada página). Las páginas siguen la misma \
numeración que los fragmentos:
{urls}

"""

_PROMPT_RECETA = """Eres un extractor de recetas. Debajo hay fragmentos de \
páginas web numerados. Elige el fragmento que mejor describa una receta de \
"{consulta}" con sus ingredientes y extráela.

Reglas:
- Copia las cantidades EXACTAMENTE como aparecen. No calcules ni conviertas.
- "unidad" solo puede ser "g", "ml", "unidad" o null. Si la página usa tazas, \
cucharadas u otra medida, pon "cantidad": null y deja la medida en "texto".
- "porciones" es el número de porciones que indica la página, o null.
- "texto" es la línea literal del ingrediente en la página.
- Nombres de ingredientes en español y genéricos ("pechuga de pollo", "arroz").
- "pasos" es un resumen breve de la preparación (máximo 6 pasos).
- Responde directamente con el JSON. No expliques tu razonamiento.

Responde SOLO con JSON:
{{"fuente": <número del fragmento>, "nombre": "<nombre de la receta>", \
"porciones": <número|null>, "ingredientes": [{{"nombre": "<ingrediente>", \
"cantidad": <número|null>, "unidad": "g"|"ml"|"unidad"|null, \
"texto": "<línea literal>"}}], "pasos": ["<paso>"]}}

Fragmentos:
{fragmentos}"""


# --- utilidades ---
def _separar_citas(m: re.Match[str]) -> str:
    salida: list[int] = []
    for parte in re.split(r"\s*[,;]\s*", m.group(1)):
        rango = re.split(r"\s*[–-]\s*", parte)
        if len(rango) == 2 and int(rango[0]) < int(rango[1]) <= int(rango[0]) + 10:
            salida.extend(range(int(rango[0]), int(rango[1]) + 1))
        else:
            salida.extend(int(x) for x in rango)
    return "".join(f"[{n}]" for n in dict.fromkeys(salida))


def _host(url: str) -> str:
    return (urlparse(url).hostname or "web").removeprefix("www.")


def _fuentes(resultados: list[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {"n": i, "titulo": r.get("titulo") or _host(r["url"]), "url": r["url"], "host": _host(r["url"])}
        for i, r in enumerate(resultados, 1)
    ]


def _texto(r: dict[str, str]) -> str:
    """El texto completo de la página si la búsqueda lo trajo; si no, el fragmento."""
    return r.get("texto") or r["contenido"]


def _fragmentos(resultados: list[dict[str, str]], limite: int = 900) -> str:
    return "\n\n".join(
        f"[{i}] {r.get('titulo') or _host(r['url'])}\n{_texto(r)[:limite]}"
        for i, r in enumerate(resultados, 1)
    )


def _con_url_context(proveedor: Any) -> bool:
    return bool(getattr(proveedor, "admite_url_context", False))


def _generar_leyendo(
    proveedor: Any,
    prompt: str,
    clave: str,
    resultados: list[dict[str, str]],
    avisos: list[str],
) -> dict[str, Any]:
    """Como _generar, pero con Gemini lee antes las páginas completas.

    Si URL Context falla (cuota, páginas que no se dejan leer), se responde
    con el texto de la búsqueda, como con cualquier otro proveedor.
    """
    if not _con_url_context(proveedor):
        return _generar(proveedor, prompt, clave)
    urls = "\n".join(f"[{i}] {r['url']}" for i, r in enumerate(resultados, 1))
    try:
        crudo, estados = proveedor.leer_urls(_LEER_PAGINAS.format(urls=urls) + prompt, timeout=120)
    except Exception as exc:
        logger.warning("URL Context falló; se usa el texto de la búsqueda: %s", exc)
        return _generar(proveedor, prompt, clave)
    datos = json_de_respuesta(crudo, clave)
    if datos is None:
        return _generar(proveedor, prompt, clave)
    leidas = sum(1 for e in estados.values() if e.endswith("SUCCESS"))
    if estados and leidas < len(resultados):
        avisos.append(
            f"Se leyeron completas {leidas} de {len(resultados)} páginas; "
            "del resto se usó el extracto del buscador."
        )
    return datos


def _generar(proveedor: Any, prompt: str, clave: str) -> dict[str, Any]:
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


def _consultar(
    buscar: Buscar, consulta: str, api_key: Optional[str], sufijo: str
) -> list[dict[str, str]]:
    if not (api_key or "").strip():
        raise BusquedaError(
            "Para investigar en internet pega tu API Key gratuita de Tavily en "
            "Configuración → Búsqueda."
        )
    return buscar(consulta, api_key.strip(), sufijo=sufijo, profundo=True)[:_MAX_FUENTES]


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples (para comparar nombres)."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[^\w\s]", " ", sin_tildes.casefold()).split())


# --- preguntas de nutrición ---
def cifras_sin_respaldo(respuesta: str, textos: list[str]) -> list[str]:
    """Cifras de la respuesta que no aparecen en ninguna de las páginas.

    Se ignoran los marcadores de cita y los enteros de un dígito (pasos de
    una lista, «2 huevos»), que rara vez son datos.
    """
    sin_citas = _CITA.sub(" ", respuesta)
    faltan: list[str] = []
    for token in _NUMERO.findall(sin_citas):
        valor = float(token.replace(",", "."))
        if valor < 10 and token.isdigit():
            continue
        if not any(aparece(valor, t) for t in textos) and token not in faltan:
            faltan.append(token)
    return faltan


def investigar(
    pregunta: str,
    *,
    api_key: Optional[str],
    proveedor: Any,
    buscar: Buscar = consultar_tavily,
) -> dict[str, Any]:
    """Responde una pregunta de nutrición con fuentes citadas.

    Devuelve ``{"respuesta", "fuentes", "avisos"}``. Lanza BusquedaError si no
    hay clave, la web no responde o la IA falla.
    """
    texto = " ".join((pregunta or "").split())
    if not texto:
        raise BusquedaError("Escribe qué quieres saber.")
    if proveedor is None:
        raise BusquedaError("Para investigar hace falta un proveedor de IA activo.")
    resultados = _consultar(buscar, texto, api_key, SUFIJO_PREGUNTA)
    if not resultados:
        return {
            "respuesta": f"No encontré fuentes que respondan «{texto}». Prueba a formularlo de otra forma.",
            "fuentes": [],
            "avisos": [],
        }
    avisos: list[str] = []
    datos = _generar_leyendo(
        proveedor,
        _PROMPT_PREGUNTA.format(pregunta=texto, fragmentos=_fragmentos(resultados, 3500)),
        "respuesta",
        resultados,
        avisos,
    )
    respuesta = str(datos.get("respuesta") or "").strip()[:_MAX_RESPUESTA]
    if not respuesta:
        raise BusquedaError("El modelo no redactó ninguna respuesta.")

    # «[1, 2, 3]» o «[1-3]» → «[1][2][3]»: la interfaz enlaza cada [n].
    respuesta = _CITA_AGRUPADA.sub(_separar_citas, respuesta)
    # Citas a fuentes inexistentes: se quitan para no apuntar a nada.
    validas = set(range(1, len(resultados) + 1))
    respuesta = _CITA.sub(lambda m: m.group(0) if int(m.group(1)) in validas else "", respuesta)

    if not _CITA.search(respuesta):
        avisos.append("La respuesta no cita ninguna fuente concreta; contrástala con los enlaces.")
    faltan = cifras_sin_respaldo(respuesta, [_texto(r) for r in resultados])
    if faltan:
        avisos.append(
            "Estas cifras no aparecen en las páginas consultadas; tómalas con cautela: "
            + ", ".join(faltan[:6])
            + "."
        )
    return {"respuesta": respuesta, "fuentes": _fuentes(resultados), "avisos": avisos}


# --- recetas de la web ---
def emparejar_alimento(nombre: str, alimentos: list[Any]) -> Optional[Any]:
    """El alimento guardado que mejor corresponde a un ingrediente, o None.

    Coincide si todas las palabras significativas del ingrediente están en
    el nombre del alimento o al revés. Entre varios, gana el más parecido en
    longitud (evita «leche» → «leche de coco»).
    """
    vacias = {"de", "del", "la", "el", "los", "las", "en", "con", "y", "a", "al", "o"}
    objetivo = {p for p in normalizar(nombre).split() if p not in vacias}
    if not objetivo:
        return None
    mejores: list[tuple[int, Any]] = []
    for a in alimentos:
        palabras = {p for p in normalizar(a.nombre).split() if p not in vacias}
        if not palabras:
            continue
        if objetivo <= palabras or palabras <= objetivo:
            mejores.append((abs(len(palabras) - len(objetivo)), a))
        elif _singular(objetivo) <= _singular(palabras) or _singular(palabras) <= _singular(objetivo):
            mejores.append((abs(len(palabras) - len(objetivo)) + 1, a))
    if not mejores:
        return None
    mejores.sort(key=lambda par: par[0])
    return mejores[0][1]


def _singular(palabras: set[str]) -> set[str]:
    return {p[:-2] if p.endswith("es") and len(p) > 4 else p[:-1] if p.endswith("s") and len(p) > 3 else p for p in palabras}


def buscar_receta_web(
    consulta: str,
    *,
    api_key: Optional[str],
    proveedor: Any,
    alimentos: list[Any],
    buscar: Buscar = consultar_tavily,
) -> dict[str, Any]:
    """Busca una receta y la devuelve como propuesta (sin guardar).

    Devuelve ``{"receta": {...} | None, "fuentes", "avisos"}``.
    """
    texto = " ".join((consulta or "").split())
    if not texto:
        raise BusquedaError("Escribe qué receta quieres buscar.")
    if proveedor is None:
        raise BusquedaError("Para leer recetas de la web hace falta un proveedor de IA activo.")
    resultados = _consultar(buscar, texto, api_key, SUFIJO_RECETA)
    if not resultados:
        return {"receta": None, "fuentes": [], "avisos": []}
    avisos: list[str] = []
    datos = _generar_leyendo(
        proveedor,
        _PROMPT_RECETA.format(consulta=texto, fragmentos=_fragmentos(resultados, 5000)),
        "ingredientes",
        resultados,
        avisos,
    )
    try:
        indice = int(datos.get("fuente"))
    except (TypeError, ValueError):
        indice = 1
    if not 1 <= indice <= len(resultados):
        indice = 1
    pagina = resultados[indice - 1]
    contenido = _texto(pagina)

    porciones = numero(datos.get("porciones"), 1000)
    if porciones is not None and (porciones <= 0 or not aparece(porciones, contenido)):
        porciones = None
    if porciones is None:
        avisos.append("La página no indica las porciones; se propone 1 porción, cámbialo al guardar si hace falta.")

    ingredientes: list[dict[str, Any]] = []
    sin_cantidad = 0
    crudos = datos.get("ingredientes")
    for ing in crudos if isinstance(crudos, list) else []:
        if not isinstance(ing, dict):
            continue
        nombre = " ".join(str(ing.get("nombre") or "").split())[:80]
        if not nombre:
            continue
        cantidad = numero(ing.get("cantidad"), 10000)
        unidad = ing.get("unidad") if ing.get("unidad") in ("g", "ml", "unidad") else None
        if cantidad is not None and (cantidad <= 0 or unidad is None or not aparece(cantidad, contenido)):
            cantidad = None
        if cantidad is None:
            unidad = None
            sin_cantidad += 1
        alimento = emparejar_alimento(nombre, alimentos)
        if alimento is not None and unidad == "unidad" and not getattr(alimento, "peso_referencia_g", None):
            # Sin peso por unidad no se puede calcular: queda como pendiente.
            cantidad, unidad = None, None
            sin_cantidad += 1
        ingredientes.append(
            {
                "nombre": nombre,
                "cantidad": cantidad,
                "unidad": unidad,
                "texto": " ".join(str(ing.get("texto") or "").split())[:160] or None,
                "alimento_id": alimento.id if alimento is not None else None,
                "alimento_nombre": alimento.nombre if alimento is not None else None,
            }
        )
        if len(ingredientes) >= 30:
            break

    if not ingredientes:
        return {"receta": None, "fuentes": _fuentes([pagina]), "avisos": avisos}
    if sin_cantidad:
        avisos.append(
            f"{sin_cantidad} ingrediente(s) sin cantidad en gramos, mililitros o unidades; "
            "no se guardan hasta que los completes."
        )
    pasos = [
        " ".join(str(p).split())[:200]
        for p in (datos.get("pasos") if isinstance(datos.get("pasos"), list) else [])
        if str(p).strip()
    ][:6]
    nombre = " ".join(str(datos.get("nombre") or "").split())[:120] or texto[:1].upper() + texto[1:]
    receta = {
        "nombre": nombre,
        "porciones": porciones,
        "ingredientes": ingredientes,
        "pasos": pasos,
        "url": pagina["url"],
        "fuente": _host(pagina["url"]),
    }
    return {"receta": receta, "fuentes": _fuentes([pagina]), "avisos": avisos}
