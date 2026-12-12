"""Lector determinista de valores nutricionales en texto de páginas web.

No usa IA: reconoce los formatos habituales de las tablas y fichas
nutricionales, en español y en inglés:

- "Una porción de 250 g aporta 400 kcal, 10 g de proteína, 15 g de grasa…"
- "Por cada 100 g: 165 kcal; proteínas 4,2 g; grasas 6,1 g; carbohidratos 23 g"
- "350 calories, 40 g carbs, 18 g protein and 12 g fat per 1 Serving (~200g)"
- "Calorías: 350 · Proteína: 18 g · Grasa: 12 g"

Devuelve opciones con el mismo formato que la extracción con IA, para que
pasen por las mismas verificaciones (cada número tiene que estar en el
texto; la conversión a 100 g la hace la app).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

_N = r"(\d+(?:[.,]\d+)?)"
_GRAMOS = r"(?:g|gr|grs|gramos|grams)\b\.?"

_KCAL = [
    # "400 kcal", "350 calories", "165 calorías"
    re.compile(_N + r"\s*(?:kcal|kilocalor[ií]as|calor[ií]as|calories|cals?)\b", re.I),
    # "Calorías: 350", "Energy (kcal) 165", "Energía 165 kcal"
    re.compile(
        r"\b(?:calor[ií]as|calories|energ[ií]a|energy|valor\s+energ[ée]tico)\s*"
        r"(?:\([^)]{0,12}\))?\s*[:=\-]?\s*" + _N + r"(?!\s*(?:kj|kJ|KJ|%|mg|g\b))",
        re.I,
    ),
]

_MACROS = {
    "proteina": r"prote[ií]nas?|proteins?",
    "grasa": r"grasas?(?:\s+total(?:es)?)?|l[ií]pidos(?:\s+totales)?|(?:total\s+)?fats?",
    "carbohidratos": r"carbohidratos|hidratos\s+de\s+carbono|carbohydrates?|carbs",
}
# "2 g de grasas saturadas" no es la grasa total.
_NO_TOTAL = r"(?!\s*(?:saturad|trans\b|monoinsat|poliinsat|insatur))"

# Dos estilos de escritura. En una misma página suele usarse uno solo, y
# mezclarlos lee mal tablas como "Protein 2 g Total Fat 14.7 g": el "2 g"
# es de la proteína, no "2 g Total Fat".
_VALOR_PRIMERO = {
    # "18 g protein", "10 g de proteína"
    campo: re.compile(
        _N + r"\s*" + _GRAMOS + r"\s*(?:de\s+)?(?:" + k + r")\b" + _NO_TOTAL, re.I
    )
    for campo, k in _MACROS.items()
}
_ETIQUETA_PRIMERO = {
    # "Proteínas: 4,2 g", "Total Fat 12g"
    campo: re.compile(
        r"\b(?:" + k + r")\b" + _NO_TOTAL + r"\s*(?:\([^)]{0,12}\))?\s*[:=\-]?\s*"
        + _N + r"\s*" + _GRAMOS,
        re.I,
    )
    for campo, k in _MACROS.items()
}

_CANTIDAD = re.compile(
    r"(?:por\s+(?:cada\s+)?|per\s+|cada\s+|porci[oó]n\s+(?:de\s+)?|raci[oó]n\s+(?:de\s+)?"
    r"|serving\s*\(?\s*~?\s*|\(\s*~?\s*)"
    + _N
    + r"\s*(g|gr|grs|gramos|grams|ml|mililitros)\b",
    re.I,
)

_VENTANA = 320  # caracteres alrededor de las kcal donde se buscan los demás valores
_CITA_ANTES = 60
_CITA_DESPUES = 200


def _float(texto: str) -> Optional[float]:
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        return None


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in base if unicodedata.category(c) != "Mn")


def es_relevante(consulta: str, texto: str) -> bool:
    """El fragmento menciona alguna palabra significativa de la consulta."""
    palabras = [p for p in re.findall(r"[a-z0-9]+", _normalizar(consulta)) if len(p) > 2]
    if not palabras:
        return True
    norm = _normalizar(texto)
    return any(p in norm for p in palabras)


def _trozos(texto: str) -> list[str]:
    """Tavily separa los fragmentos de una misma página con «[...]»."""
    return [t.strip() for t in re.split(r"\s*\[\s*\.\.\.\s*\]\s*", texto) if t.strip()]


def leer_valores(consulta: str, texto: str) -> Optional[dict[str, Any]]:
    """Mejor opción encontrada en el texto, o None si no hay kcal reconocibles."""
    mejor: Optional[dict[str, Any]] = None
    mejor_puntos = -1
    for trozo in _trozos(texto):
        for patron in _KCAL:
            for m in patron.finditer(trozo):
                kcal = _float(m.group(1))
                if kcal is None or kcal <= 0:
                    continue
                ini = max(0, m.start() - _VENTANA)
                fin = min(len(trozo), m.end() + _VENTANA)
                ventana = trozo[ini:fin]
                centro = m.start() - ini
                opcion = _opcion(consulta, kcal, ventana, centro)
                puntos = sum(opcion[c] is not None for c in _MACROS) + (
                    1 if opcion["cantidad"] is not None else 0
                )
                if puntos > mejor_puntos:
                    mejor, mejor_puntos = opcion, puntos
    return mejor


def _cercano(patrones: list[re.Pattern], ventana: str, centro: int) -> Optional[re.Match]:
    candidatos = [m for p in patrones for m in p.finditer(ventana)]
    if not candidatos:
        return None
    return min(candidatos, key=lambda m: abs(m.start() - centro))


def _cita(ventana: str, centro: int) -> str:
    """Trozo corto alrededor de las kcal: la ventana amplia puede incluir
    menús o encabezados de la página que no aportan nada a la cita."""
    ini = max(0, centro - _CITA_ANTES)
    fin = min(len(ventana), centro + _CITA_DESPUES)
    # Sin cortar palabras por la mitad.
    while ini > 0 and not ventana[ini - 1].isspace():
        ini -= 1
    while fin < len(ventana) and not ventana[fin].isspace():
        fin += 1
    return " ".join(ventana[ini:fin].split())


def _opcion(consulta: str, kcal: float, ventana: str, centro: int) -> dict[str, Any]:
    opcion: dict[str, Any] = {
        "nombre": consulta[:1].upper() + consulta[1:],
        "kcal": kcal,
        "cantidad": None,
        "unidad": "g",
        "cita": _cita(ventana, centro),
    }
    # Se elige el estilo que reconoce más macronutrientes en esta zona; en
    # empate, «etiqueta: valor», el de las tablas nutricionales.
    estilos = (_ETIQUETA_PRIMERO, _VALOR_PRIMERO)
    estilo = max(
        estilos,
        key=lambda e: sum(bool(e[c].search(ventana)) for c in _MACROS),
    )
    for campo in _MACROS:
        m = _cercano([estilo[campo]], ventana, centro)
        opcion[campo] = _float(m.group(1)) if m else None
    m = _cercano([_CANTIDAD], ventana, centro)
    if m:
        cantidad = _float(m.group(1))
        if cantidad and cantidad > 0:
            opcion["cantidad"] = cantidad
            opcion["unidad"] = "ml" if m.group(2).lower().startswith(("ml", "mili")) else "g"
    return opcion
