"""Completar los nutrientes que le faltan a un alimento ya guardado.

Solo propone: nunca reemplaza un valor que el usuario ya tiene y nada se
guarda hasta que elige una opción y la confirma.
"""

from __future__ import annotations

from typing import Any

from app.models.domain import Alimento
from app.models.nutrientes import CAMPOS_EXTRA_POR_100, NUTRIENTES_EXTRA
from app.search.base import CandidatoAlimento

CAMPOS_COMPLETABLES = (
    "kcal_por_100",
    "proteina_g_por_100",
    "grasa_g_por_100",
    "carbo_g_por_100",
    *CAMPOS_EXTRA_POR_100,
)
_ETIQUETAS = {
    "kcal_por_100": ("Energía", "kcal"),
    "proteina_g_por_100": ("Proteína", "g"),
    "grasa_g_por_100": ("Grasa", "g"),
    "carbo_g_por_100": ("Carbohidratos", "g"),
    **{n.campo_por_100: (n.etiqueta, n.unidad) for n in NUTRIENTES_EXTRA},
}
# Diferencia a partir de la cual probablemente no es el mismo alimento
# (crudo y cocido, entero y desnatado…). El margen fijo evita avisos en
# alimentos con muy pocas calorías.
_DIFERENCIA_KCAL = 0.2
_MARGEN_KCAL = 15.0
_MAX_NOTAS = 1000


def campos_que_faltan(alimento: Alimento) -> list[str]:
    return [c for c in CAMPOS_COMPLETABLES if getattr(alimento, c) is None]


def proponer(alimento: Alimento, candidato: CandidatoAlimento) -> dict[str, Any]:
    """Valores del candidato que el alimento no tiene, con avisos."""
    valores = [
        {
            "campo": c,
            "etiqueta": _ETIQUETAS[c][0],
            "unidad": _ETIQUETAS[c][1],
            "valor": getattr(candidato, c),
        }
        for c in campos_que_faltan(alimento)
        if getattr(candidato, c) is not None
    ]
    avisos: list[str] = []
    if candidato.unidad_base != alimento.unidad_base.value:
        avisos.append(
            f"Estos valores son por 100 {candidato.unidad_base} y tu alimento está "
            f"por 100 {alimento.unidad_base.value}: no son equivalentes en líquidos densos."
        )
    a, b = alimento.kcal_por_100, candidato.kcal_por_100
    if a is not None and b is not None and abs(a - b) > max(_MARGEN_KCAL, a * _DIFERENCIA_KCAL):
        avisos.append(
            f"Tiene {b:.0f} kcal y el tuyo {a:.0f}: puede ser otro alimento o preparación."
        )
    return {"valores": valores, "avisos": avisos}


def aplicar(alimento: Alimento, valores: dict[str, Any], origen: str) -> Alimento:
    """Añade ``valores`` al alimento y anota de dónde salieron.

    Rechaza cualquier campo que ya tenga valor: completar no es editar.
    """
    faltan = set(campos_que_faltan(alimento))
    limpios = {c: v for c, v in valores.items() if v is not None}
    ajenos = sorted(set(limpios) - faltan)
    if ajenos:
        raise ValueError(
            "Solo se pueden completar datos que faltan; ya existen o no son válidos: "
            + ", ".join(ajenos)
            + "."
        )
    if not limpios:
        raise ValueError("No hay ningún dato para completar.")
    nombres = ", ".join(_ETIQUETAS[c][0].lower() for c in CAMPOS_COMPLETABLES if c in limpios)
    nota = f"Completado ({nombres}): {origen.strip() or 'origen no indicado.'}"
    notas = f"{alimento.notas}\n{nota}" if alimento.notas else nota
    datos = alimento.model_dump(mode="json")
    datos.update(limpios)
    # La nota del usuario no se recorta: si no cabe la nuestra, no se añade.
    if len(notas) <= _MAX_NOTAS:
        datos["notas"] = notas
    return Alimento.model_validate(datos)
