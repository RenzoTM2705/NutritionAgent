"""Decide dónde buscar cada pregunta. Python, sin IA: es barato y predecible."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.core.texto import normalizar

Modo = Literal["auto", "web", "profundo"]

_CIENCIA = re.compile(
    r"\b(?:segur[oa]s?|seguridad|riesgos?|efectos?|dan[oa]|danin[oa]|sirven?|funcionan?|cura[rn]?|previenen?|"
    r"prevenir|ayudan?|mejoran?|empeoran?|aumentan?|afectan?|baja[rn]?|reduce[n]?|causan?|provocan?|"
    r"beneficios?|perjudic\w*|estudios?|evidencia|cientific\w*|enferm\w*|presion|hipertens\w*|diabet\w*|"
    r"colesterol|rinon\w*|renal\w*|higado|corazon|cardio\w*|cancer|embaraz\w*|lactancia|suplement\w*|"
    r"creatina|cafeina|ayuno|cetogenic\w*|keto|microbiota|inflama\w*|deficiencia|anemia|dosis|toxic\w*|"
    r"necesit\w*|recomend\w*|cuant[oa]s?)\b"
)


@dataclass(frozen=True)
class Ruta:
    literatura: bool
    web: bool
    consultas: int
    fuentes: int
    segundos: float


def es_ciencia(pregunta: str, tema: str = "nutricion") -> bool:
    return tema == "salud" or bool(_CIENCIA.search(normalizar(pregunta)))


def elegir_ruta(
    pregunta: str,
    *,
    tema: str = "nutricion",
    modo: Modo = "auto",
    hay_web: bool = True,
    hay_literatura: bool = True,
) -> Ruta:
    """Fuentes y límites de la búsqueda.

    - auto: ciencia y salud en literatura médica más web; lo práctico, en la web.
    - web: solo la web.
    - profundo: todo, con más consultas y más tiempo.

    Sin web configurada, la literatura responde lo que pueda.
    """
    if modo == "profundo":
        return Ruta(hay_literatura, hay_web, consultas=6, fuentes=10, segundos=90)
    if modo == "web" and hay_web:
        return Ruta(False, True, consultas=2, fuentes=5, segundos=30)
    literatura = hay_literatura and (not hay_web or es_ciencia(pregunta, tema))
    return Ruta(literatura, hay_web, consultas=2, fuentes=5, segundos=30)
