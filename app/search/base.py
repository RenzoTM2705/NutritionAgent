"""Tipos comunes de la búsqueda de alimentos fuera de la bóveda."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Optional

from app import __version__
from app.models.nutrientes import CAMPOS_EXTRA_POR_100

USER_AGENT = f"NutritionAgent/{__version__} (app de escritorio)"

# Mismos límites que app/models/domain.py: un valor fuera de rango es un
# error de la fuente y se descarta en lugar de romper el guardado.
MAX_KCAL = 2000.0
MAX_MACRO = 200.0

# "verificado": viene de una base de datos nutricional estructurada.
# "web": lo extrajo la IA de una página; se muestra con aviso y evidencia.
Confianza = Literal["verificado", "web"]


class BusquedaError(Exception):
    """No se pudo consultar una fuente externa."""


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
    # Nombre en español para guardar (USDA devuelve la descripción en inglés).
    nombre_es: Optional[str] = None
    confianza: Confianza = "verificado"
    # Texto literal de la página del que salieron los valores (solo web).
    evidencia: Optional[str] = None
    avisos: list[str] = field(default_factory=list)
    sodio_mg_por_100: Optional[float] = None
    potasio_mg_por_100: Optional[float] = None
    fosforo_mg_por_100: Optional[float] = None
    fibra_g_por_100: Optional[float] = None
    azucares_g_por_100: Optional[float] = None
    grasa_saturada_g_por_100: Optional[float] = None

    def extras_conocidos(self) -> dict[str, float]:
        """Nutrientes adicionales con valor, listos para crear el Alimento."""
        return {
            c: v for c in CAMPOS_EXTRA_POR_100 if (v := getattr(self, c)) is not None
        }

    def notas(self) -> str:
        """Texto para el campo notas: de dónde salieron los valores."""
        partes = []
        if self.marca:
            partes.append(f"Marca: {self.marca}.")
        if self.confianza == "web":
            partes.append(
                f"Valores extraídos por IA de {self.url or self.fuente}; revísalos."
            )
        else:
            origen = f"Valores de {self.fuente}"
            if self.codigo:
                # USDA ya trae prefijo ("FDC 168917"); OFF es un código de barras.
                etiqueta = self.codigo if self.codigo.startswith("FDC") else f"código {self.codigo}"
                origen += f" ({etiqueta})"
            partes.append(origen + ".")
        return " ".join(partes)

    def to_dict(self) -> dict[str, Any]:
        datos = asdict(self)
        datos["notas"] = self.notas()
        return datos


def json_de_respuesta(crudo: str, clave: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Objeto JSON de la respuesta de un modelo, aunque venga con adornos.

    Los modelos de razonamiento escriben a veces su razonamiento antes del
    JSON (o dentro de <think>…</think>), y otros lo envuelven en ```json```.
    Se devuelve el último objeto válido; si se indica ``clave``, el último que
    la contenga. None si no hay ninguno.
    """
    texto = re.sub(r"<think>.*?</think>", "", crudo or "", flags=re.S)
    decodificador = json.JSONDecoder()
    encontrados: list[dict[str, Any]] = []
    for m in re.finditer(r"\{", texto):
        try:
            obj, _ = decodificador.raw_decode(texto, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            encontrados.append(obj)
    if clave is not None:
        encontrados = [o for o in encontrados if clave in o]
    return encontrados[-1] if encontrados else None


def numero(valor: Any, maximo: float) -> Optional[float]:
    """Número válido en [0, maximo] o None. Nunca convierte lo desconocido en 0."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        n = float(str(valor).replace(",", ".")) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        return None
    if n != n or n < 0 or n > maximo:  # NaN o fuera de rango
        return None
    return n
