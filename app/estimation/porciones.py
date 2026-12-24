"""Alimentos comunes con sus medidas caseras (porciones.json, datos de USDA).

Los valores por 100 g y los gramos de cada medida son de USDA; cuántas medidas
lleva una porción corriente es criterio de la app y siempre se muestra como
supuesto. Crudo y cocido son alimentos distintos.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from app.core.texto import raices

Estado = Literal["crudo", "cocido"]

_RUTA = Path(__file__).resolve().parent / "porciones.json"

# Una medida a ojo no es exacta aunque USDA dé un solo peso.
_MARGEN = 0.15
_ML_TAZA = 240.0
_ML = {"taza": _ML_TAZA, "vaso": _ML_TAZA, "cucharada": 15.0, "cucharadita": 5.0, "pizca": 0.3, "copa": 180.0, "lata": 355.0}
# Palabras del usuario -> clave de «medidas».
_SINONIMOS = {
    "rebanada": "tajada", "rodaja": "tajada", "lonja": "tajada", "loncha": "tajada",
    "pieza": "unidad", "filete": "unidad", "vaso": "taza", "pedazo": "trozo",
}
_PLURALES = {
    "unidad": "unidades", "cucharadita": "cucharaditas", "cucharada": "cucharadas",
    "taza": "tazas", "tajada": "tajadas", "presa": "presas", "diente": "dientes",
    "hoja": "hojas", "lata": "latas", "copa": "copas", "trozo": "trozos",
    "barra": "barras", "atado": "atados", "sobre": "sobres", "pizca": "pizcas", "vaso": "vasos", "porcion": "porciones", "plato": "platos",
}
_FRACCIONES = {0.25: "¼", 0.33: "⅓", 0.35: "⅓", 0.5: "½", 0.67: "⅔", 0.65: "⅔", 0.75: "¾"}

# Palabras que no cambian de qué alimento se trata.
_NEUTRAS = frozenset().union(
    *(raices(p) for p in (
        "fresco fresca natural casero picado picada trozo trozos rodaja rodajas tajada "
        "cocido cocida crudo cruda hervido hervida sancochado sancochada guisado guisada "
        "vapor plancha horno desmenuzado desmenuzada rallado rallada grande pequeño "
        "mediano maduro madura sin piel hueso deshuesado entero entera cubos tiras "
        "blanco amarillo amarilla rojo roja graneado limpio freir opcional salteado salteada mixto"
    ).split())
)


@dataclass(frozen=True)
class AlimentoComun:
    nombre: str
    alias: tuple[str, ...]
    estado: str  # crudo | cocido | listo
    fdc_id: int
    base: str
    por_100: dict[str, float]
    medidas: dict[str, tuple[float, float, float]]
    porcion_medida: str
    porcion: tuple[float, float, float]

    @property
    def fuente(self) -> str:
        return f"USDA FDC {self.fdc_id}"


@dataclass(frozen=True)
class Cantidad:
    """Gramos (o ml) con su rango y cómo se llegó a ellos."""

    central: float
    minimo: float
    maximo: float
    texto: str
    exacta: bool = False
    supuesta: bool = False


@lru_cache(maxsize=1)
def alimentos_comunes() -> tuple[AlimentoComun, ...]:
    datos = json.loads(_RUTA.read_text(encoding="utf-8"))
    return tuple(
        AlimentoComun(
            nombre=a["nombre"],
            alias=tuple(a["alias"]),
            estado=a["estado"],
            fdc_id=a["fdc_id"],
            base=a["base"],
            por_100=a["por_100"],
            medidas={k: tuple(v) for k, v in a["medidas"].items()},
            porcion_medida=a["porcion"]["medida"],
            porcion=tuple(a["porcion"]["cantidad"]),
        )
        for a in datos["alimentos"]
    )


@lru_cache(maxsize=1)
def _indice() -> tuple[tuple[frozenset[str], AlimentoComun], ...]:
    return tuple(
        (frozenset(raices(nombre)), a)
        for a in alimentos_comunes()
        for nombre in (a.nombre, *a.alias)
    )


def por_fdc(fdc_id: int) -> Optional[AlimentoComun]:
    return next((a for a in alimentos_comunes() if a.fdc_id == fdc_id), None)


def buscar_comun(nombre: str, estado: Optional[str] = None) -> Optional[AlimentoComun]:
    """El alimento común que corresponde al nombre y al estado, o None.

    Si el nombre lleva una palabra que cambia el alimento («leche condensada»,
    «torta de choclo»), no se aproxima al genérico. Pedir algo crudo nunca
    devuelve uno cocido; al revés solo pasa si no hay versión cocida.
    """
    palabras = raices(nombre)
    if not palabras:
        return None
    if estado is None:
        estado = _estado_escrito(palabras)
    preferidos = ("crudo", "listo") if estado == "crudo" else ("cocido", "listo", "crudo")
    mejores: list[tuple[int, int, int, AlimentoComun]] = []
    for orden, (clave, a) in enumerate(_indice()):
        if a.estado not in preferidos or not clave <= palabras:
            continue
        if not (palabras - clave) <= _NEUTRAS:
            continue
        # Gana el alias más específico; después, el estado; después, la tabla.
        mejores.append((-len(clave - _NEUTRAS), preferidos.index(a.estado), orden, a))
    if not mejores:
        return None
    return min(mejores, key=lambda m: m[:3])[3]


def _estado_escrito(palabras: set[str]) -> Optional[str]:
    if palabras & (raices("crudo") | raices("cruda")):
        return "crudo"
    if palabras & (raices("cocido") | raices("cocida")):
        return "cocido"
    return None


def _numero(n: float) -> str:
    entero = int(n)
    fraccion = _FRACCIONES.get(round(n - entero, 2))
    if fraccion:
        return f"{entero} {fraccion}" if entero else fraccion
    return f"{n:.1f}".rstrip("0").rstrip(".")


def describir_medida(n: float, medida: str) -> str:
    """«1 ½ tazas», «½ unidad»."""
    nombre = medida if n <= 1 else _PLURALES.get(medida, medida)
    return f"{_numero(n)} {'porción' if nombre == 'porcion' else nombre}"


def singular_medida(medida: str) -> str:
    """«cucharadas» -> «cucharada», «libras» -> «libra»."""
    for singular, plural in _PLURALES.items():
        if medida == plural:
            return singular
    return medida[:-1] if len(medida) > 3 and medida.endswith("s") else medida


def _con_margen(central: float, sizes: tuple[float, float, float]) -> tuple[float, float]:
    minimo, medio, maximo = sizes
    if minimo == maximo:
        return central * (1 - _MARGEN), central * (1 + _MARGEN)
    return central * minimo / medio, central * maximo / medio


def _gramos_medida(comun: AlimentoComun, medida: str) -> Optional[tuple[float, float, float]]:
    if medida in comun.medidas:
        return comun.medidas[medida]
    medida = _SINONIMOS.get(medida, medida)
    if medida in comun.medidas:
        return comun.medidas[medida]
    # Entre medidas de volumen la proporción es fija: 16 cucharadas por taza.
    ml = _ML.get(medida)
    if ml:
        for otra in ("taza", "cucharada", "cucharadita"):
            if otra in comun.medidas:
                return tuple(g * ml / _ML[otra] for g in comun.medidas[otra])  # type: ignore[return-value]
    return None


def cantidad_exacta(valor: float, unidad: str = "g") -> Cantidad:
    return Cantidad(valor, valor, valor, f"{_numero(valor)} {unidad}", exacta=True)


def resolver_cantidad(
    comun: AlimentoComun,
    cantidad: Optional[float] = None,
    medida: Optional[str] = None,
    tamano: Optional[str] = None,
) -> Cantidad:
    """Gramos con rango a partir de lo que dijo el usuario (o de nada)."""
    if cantidad and medida is None:  # «dos panes»
        medida = next((m for m in ("unidad", "presa", "tajada") if m in comun.medidas), None)
    if cantidad and medida in ("g", "kg"):
        return cantidad_exacta(cantidad * (1000 if medida == "kg" else 1))
    if cantidad and medida == "ml":
        taza = _gramos_medida(comun, "taza")
        if taza:
            g = cantidad * taza[1] / _ML_TAZA
            return Cantidad(g, g, g, f"{_numero(cantidad)} ml", exacta=True)
    pesos = _gramos_medida(comun, medida) if medida else None
    if pesos:
        n = cantidad or 1.0
        if tamano == "pequeno":
            pesos = (pesos[0],) * 3
        elif tamano == "grande":
            pesos = (pesos[2],) * 3
        central = n * pesos[1]
        minimo, maximo = _con_margen(central, pesos)
        texto = describir_medida(n, medida or "")
        if tamano in ("pequeno", "grande"):
            texto += {"pequeno": " (pequeño)", "grande": " (grande)"}[tamano]
        return Cantidad(central, minimo, maximo, texto, supuesta=cantidad is None)

    # Sin cantidad útil: la porción corriente de la tabla.
    gramos = 1.0 if comun.porcion_medida == "gramos" else comun.medidas[comun.porcion_medida][1]
    n_min, n_med, n_max = comun.porcion
    if tamano == "pequeno":
        n_med = (n_min + n_med) / 2
    elif tamano == "grande":
        n_med = (n_med + n_max) / 2
    veces = cantidad if cantidad and medida in (None, "plato", "porcion") else 1.0
    texto = (
        f"{_numero(n_med * veces)} g"
        if comun.porcion_medida == "gramos"
        else describir_medida(round(n_med * veces, 2), comun.porcion_medida)
    )
    return Cantidad(
        n_med * gramos * veces, n_min * gramos * veces, n_max * gramos * veces, texto, supuesta=True
    )


def opciones_porcion(comun: AlimentoComun) -> list[dict[str, object]]:
    """Poco, normal y mucho, para responder a la pregunta con un clic."""
    gramos = 1.0 if comun.porcion_medida == "gramos" else comun.medidas[comun.porcion_medida][1]
    salida: list[dict[str, object]] = []
    for n in sorted(set(comun.porcion)):
        g = round(n * gramos)
        texto = f"{g} g" if comun.porcion_medida == "gramos" else describir_medida(n, comun.porcion_medida)
        salida.append({"texto": texto, "gramos": g})
    return salida


def cantidad_en_ml(cantidad: Optional[float], medida: Optional[str]) -> Optional[Cantidad]:
    """Para alimentos del usuario medidos en ml; sin densidades inventadas."""
    if not cantidad:
        return None
    if medida == "ml":
        return cantidad_exacta(cantidad, "ml")
    ml = _ML.get(medida or "")
    if ml is None:
        return None
    central = cantidad * ml
    return Cantidad(
        central, central * (1 - _MARGEN), central * (1 + _MARGEN), describir_medida(cantidad, medida or "")
    )
