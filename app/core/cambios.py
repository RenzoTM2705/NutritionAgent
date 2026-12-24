"""De dónde sale lo que excede un límite en una receta, y qué cambiaría.

Cada propuesta se recalcula entera: no hay cifras estimadas ni IA.
"""

from __future__ import annotations

from typing import Any, Optional

from app.core.errors import NutritionError
from app.core.nutrition import calcular_receta
from app.core.texto import raices
from app.extensions.reglas import NOMBRES, MotorReglas, cifra, medidas_receta, nombres_receta
from app.models.domain import Alimento, IngredienteReceta, Receta
from app.storage.vault import Vault

MAX_CAMBIOS = 3
# Un cambio que baja menos que esto no merece el esfuerzo.
MEJORA_MINIMA = 0.1


def _por_porcion(receta: Receta, campo: str, vault: Vault) -> Optional[float]:
    try:
        return medidas_receta(calcular_receta(receta, vault))[campo].minimo
    except NutritionError:
        return None


def proponer_cambios(receta: Receta, motor: MotorReglas, vault: Vault) -> list[dict[str, Any]]:
    """Por cada máximo superado o casi: el motivo y hasta 3 cambios concretos."""
    alimentos = {a.id: a for a in vault.read_alimentos()}
    try:
        medidas = medidas_receta(calcular_receta(receta, vault))
    except NutritionError:
        return []
    estados = {e.regla: e.estado for e in motor.evaluar_porcion(medidas, [])}
    salida = []
    for l in motor.limites:
        campo = l.regla.metrica
        clave = f"{l.paquete.id}/{l.regla.id}"
        total = medidas[campo].minimo
        if l.maximo is None or estados.get(clave) not in ("supera", "cerca") or not total:
            continue
        titulo, unidad = NOMBRES[campo]
        aportes = sorted(
            (
                (v, i) for i, ing in enumerate(receta.ingredientes)
                if ing.alimento_id in alimentos
                and (v := _por_porcion(receta.model_copy(
                    update={"ingredientes": [ing], "sin_contar": [], "al_gusto": []}), campo, vault))
            ),
            key=lambda par: -par[0],
        )
        if not aportes:
            continue
        mayor, indice = aportes[0]
        nombre = alimentos[receta.ingredientes[indice].alimento_id].nombre
        parte = mayor / total
        if parte >= 0.8:
            motivo = f"Casi todo viene de {nombre} ({cifra(mayor, unidad)})."
        elif parte >= 0.5:
            motivo = f"La mayor parte viene de {nombre} ({cifra(mayor, unidad)})."
        else:
            motivo = "Lo que más aporta: " + " y ".join(
                f"{alimentos[receta.ingredientes[i].alimento_id].nombre} ({cifra(v, unidad)})" for v, i in aportes[:2]
            ) + "."
        cambios = []
        for texto, ingrediente in _alternativas(receta, indice, campo, motor, alimentos):
            nueva = receta.model_copy(update={"ingredientes": [
                ingrediente if i == indice else ing for i, ing in enumerate(receta.ingredientes)
            ]})
            despues = _por_porcion(nueva, campo, vault)
            if despues is None or despues > total * (1 - MEJORA_MINIMA):
                continue
            evaluadas = motor.evaluar_porcion(medidas_receta(calcular_receta(nueva, vault)), nombres_receta(nueva, alimentos))
            cambios.append({
                "texto": texto,
                "antes": cifra(total, unidad),
                "despues": cifra(despues, unidad),
                "estado": next(e.estado for e in evaluadas if e.regla == clave),
            })
            if len(cambios) == MAX_CAMBIOS:
                break
        salida.append({"regla": clave, "titulo": titulo, "motivo": motivo, "cambios": cambios})
    return salida


def _alternativas(
    receta: Receta, indice: int, campo: str, motor: MotorReglas, alimentos: dict[str, Alimento]
) -> list[tuple[str, IngredienteReceta]]:
    ing = receta.ingredientes[indice]
    actual = alimentos[ing.alimento_id]
    densidad = getattr(actual, f"{campo}_por_100") or 0
    propias = raices(actual.nombre)
    parecidos = []
    # Solo con gramos o ml la misma cantidad equivale a la misma cantidad.
    if ing.unidad.value == actual.unidad_base.value:
        for a in alimentos.values():
            otra = getattr(a, f"{campo}_por_100")
            if (
                a.id != actual.id and a.unidad_base == actual.unidad_base and otra is not None
                and otra < densidad * 0.7 and propias & raices(a.nombre)
                and len(propias & raices(a.nombre)) * 2 >= len(propias)
                and not motor.evitar([a.nombre])
            ):
                parecidos.append((otra, a))
    salida = [
        (f"Cambia {actual.nombre} por {a.nombre}, la misma cantidad",
         ing.model_copy(update={"alimento_id": a.id, "cantidad_min": None, "cantidad_max": None}))
        for _, a in sorted(parecidos, key=lambda par: par[0])[:2]
    ]
    for fraccion, texto in ((0.5, "la mitad"), (0.25, "la cuarta parte")):
        salida.append((
            f"Usa {texto} de {actual.nombre}",
            ing.model_copy(update={"cantidad": ing.cantidad * fraccion, "cantidad_min": None, "cantidad_max": None}),
        ))
    return salida
