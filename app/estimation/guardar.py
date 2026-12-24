"""Convierte una estimación confirmada en una receta personal.

Se llama solo cuando el usuario pulsa guardar. Los ingredientes que no estaban
en sus alimentos se añaden con su fuente, porque una receta los referencia.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from app.core.catalogo import id_unico
from app.core.errors import NutritionError
from app.estimation.motor import Estimacion, Ingrediente, alimento_de
from app.models.domain import Alimento, IngredienteReceta, Receta, Unidad


def _mismo(a: Alimento, b: Alimento) -> bool:
    """El mismo alimento ya guardado por una estimación anterior."""
    return a.fuente == b.fuente and a.nombre == b.nombre and a.kcal_por_100 == b.kcal_por_100


def _nombre_libre(nombre: str, usados: set[str], detalle: str) -> str:
    if nombre.casefold() not in usados:
        return nombre
    candidato = f"{nombre[:100]} ({detalle})"
    n = 2
    while candidato.casefold() in usados:
        candidato = f"{nombre[:100]} ({detalle}, {n})"
        n += 1
    return candidato


def preparar(
    estimacion: Estimacion,
    alimentos: Sequence[Alimento],
    recetas: Sequence[Receta],
    *,
    hoy: date,
) -> tuple[list[Alimento], Receta]:
    """(alimentos nuevos, receta). No escribe nada."""
    validos = [i for i in estimacion.ingredientes if i.clave and i.cantidad]
    if not validos:
        raise NutritionError("No hay ningún ingrediente con datos y cantidad para guardar.")

    todos = list(alimentos)
    nuevos: list[Alimento] = []
    partes: list[IngredienteReceta] = []
    for i in validos:
        alimento = _guardado_o_nuevo(i, alimentos, todos, nuevos)
        # Con rango solo si lo hay; una cantidad exacta no lo necesita.
        con_rango = not i.exacta and i.minimo and i.maximo and i.minimo < i.maximo
        partes.append(
            IngredienteReceta(
                alimento_id=alimento.id,
                cantidad=round(i.cantidad, 1),  # type: ignore[arg-type]
                unidad=Unidad(i.unidad),
                cantidad_min=round(i.minimo, 1) if con_rango else None,  # type: ignore[arg-type]
                cantidad_max=round(i.maximo, 1) if con_rango else None,  # type: ignore[arg-type]
            )
        )

    fuera = [i.nombre for i in estimacion.ingredientes if i not in validos]
    notas = [f"Estimación del {hoy.isoformat()}: cantidades aproximadas."]
    if fuera:
        notas.append(f"Sin contar: {', '.join(fuera)}.")
    notas.extend(estimacion.supuestos)

    base = " ".join(estimacion.plato.split())[:100] or "Comida estimada"
    nombre = _nombre_libre(
        base[:1].upper() + base[1:], {r.nombre.casefold() for r in recetas}, hoy.isoformat()
    )
    return nuevos, Receta(
        id=id_unico(nombre, (r.id for r in recetas), respaldo="estimacion"),
        nombre=nombre,
        ingredientes=partes,
        rendimiento_porciones=1.0,
        notas=" ".join(notas)[:1000],
        origen="estimacion",
        confianza=estimacion.confianza,
    )


def _guardado_o_nuevo(
    i: Ingrediente,
    alimentos: Sequence[Alimento],
    todos: list[Alimento],
    nuevos: list[Alimento],
) -> Alimento:
    alimento = alimento_de(i, alimentos)
    if alimento is None:
        raise NutritionError(f"«{i.nombre}» ya no está en tus alimentos.")
    if i.clave.startswith("tuyo:"):
        return alimento
    existente = next((a for a in todos if _mismo(a, alimento)), None)
    if existente is not None:
        return existente
    nombre = _nombre_libre(
        alimento.nombre, {a.nombre.casefold() for a in todos}, (alimento.fuente or "estimado")[:15]
    )
    nuevo = alimento.model_copy(
        update={"id": id_unico(nombre, (a.id for a in todos), respaldo="alimento"), "nombre": nombre}
    )
    todos.append(nuevo)
    nuevos.append(nuevo)
    return nuevo
