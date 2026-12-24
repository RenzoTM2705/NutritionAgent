"""Recetas de la web para el agente.

Usa la misma búsqueda que los alimentos (Tavily) con otro enfoque y pasa las
páginas al proveedor de IA para que extraiga la receta. Las cantidades y las
porciones solo se aceptan si están escritas en la página; si no, quedan sin
indicar. Las preguntas de nutrición van por app/research/motor.py.

Nada se guarda aquí: la receta vuelve como propuesta y el usuario decide.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from app.core.texto import VACIAS, normalizar, raices
from app.prompts import cargar_prompt
from app.research.lectura import generar_leyendo, host
from app.search.base import BusquedaError, numero
from app.search.web import aparece, consultar_tavily

Buscar = Callable[..., list[dict[str, str]]]

SUFIJO_RECETA = "receta ingredientes cantidades gramos porciones"
_MAX_FUENTES = 5
_PROMPT_RECETA = cargar_prompt("extraer_receta")


def _fuentes(resultados: list[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {"n": i, "titulo": r.get("titulo") or host(r["url"]), "url": r["url"], "host": host(r["url"])}
        for i, r in enumerate(resultados, 1)
    ]


def _texto(r: dict[str, str]) -> str:
    """El texto completo de la página si la búsqueda lo trajo; si no, el fragmento."""
    return r.get("texto") or r["contenido"]


def _fragmentos(resultados: list[dict[str, str]], limite: int) -> str:
    return "\n\n".join(
        f"[{i}] {r.get('titulo') or host(r['url'])}\n{_texto(r)[:limite]}"
        for i, r in enumerate(resultados, 1)
    )


def emparejar_alimento(nombre: str, alimentos: list[Any]) -> Optional[Any]:
    """El alimento guardado que mejor corresponde a un ingrediente, o None.

    Coincide si todas las palabras significativas del ingrediente están en
    el nombre del alimento o al revés. Entre varios, gana el más parecido en
    longitud (evita «leche» → «leche de coco»).
    """
    objetivo = {p for p in normalizar(nombre).split() if p not in VACIAS}
    if not objetivo:
        return None
    mejores: list[tuple[int, Any]] = []
    for a in alimentos:
        palabras = {p for p in normalizar(a.nombre).split() if p not in VACIAS}
        if not palabras:
            continue
        if objetivo <= palabras or palabras <= objetivo:
            mejores.append((abs(len(palabras) - len(objetivo)), a))
        elif raices(nombre) <= raices(a.nombre) or raices(a.nombre) <= raices(nombre):
            mejores.append((abs(len(palabras) - len(objetivo)) + 1, a))
    if not mejores:
        return None
    mejores.sort(key=lambda par: par[0])
    return mejores[0][1]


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
    clave = (api_key or "").strip()
    if not clave:
        raise BusquedaError(
            "Para buscar recetas en internet pega tu API Key gratuita de Tavily en "
            "Configuración → Búsqueda."
        )
    resultados = buscar(texto, clave, sufijo=SUFIJO_RECETA, profundo=True)[:_MAX_FUENTES]
    if not resultados:
        return {"receta": None, "fuentes": [], "avisos": []}
    avisos: list[str] = []
    datos = generar_leyendo(
        proveedor,
        _PROMPT_RECETA.format(consulta=texto, fragmentos=_fragmentos(resultados, 5000)),
        "ingredientes",
        {i: r["url"] for i, r in enumerate(resultados, 1)},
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
        "fuente": host(pagina["url"]),
    }
    return {"receta": receta, "fuentes": _fuentes([pagina]), "avisos": avisos}
