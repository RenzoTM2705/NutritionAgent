"""Totales de nutrientes que no todos los alimentos conocen.

Un total incompleto nunca se presenta como exacto: queda en ``None`` y la
cobertura guarda la suma de lo conocido («al menos 900 mg, faltan 2»).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Optional

from app.core.results import Cobertura, ItemCalculado
from app.models.nutrientes import CAMPOS_EXTRA


def cobertura_items(items: Sequence[ItemCalculado]) -> dict[str, Cobertura]:
    """Cobertura de cada nutriente adicional en una lista de items."""
    salida: dict[str, Cobertura] = {}
    for campo in CAMPOS_EXTRA:
        completos = [getattr(it.nutrientes, campo) for it in items]
        # Una receta incompleta aporta al mínimo lo que sí se conoce de ella.
        aportes = [
            v if v is not None else it.parciales.get(campo)
            for v, it in zip(completos, items)
        ]
        conocidos = [v for v in aportes if v is not None]
        salida[campo] = Cobertura(
            conocidos=sum(1 for v in completos if v is not None),
            total=len(items),
            minimo=float(sum(conocidos)) if conocidos else None,
        )
    return salida


def cobertura_dias(dias: Sequence[dict[str, Cobertura]]) -> dict[str, Cobertura]:
    """Promedio diario mínimo; ``conocidos`` cuenta los días completos.

    Un día sin ningún dato suma 0 al mínimo, así que el resultado es siempre
    una cota inferior y solo es exacto si todos los días están completos.
    """
    salida: dict[str, Cobertura] = {}
    for campo in CAMPOS_EXTRA:
        del_campo = [d[campo] for d in dias if campo in d]
        minimos = [c.minimo for c in del_campo if c.minimo is not None]
        if minimos:
            salida[campo] = Cobertura(
                conocidos=sum(1 for c in del_campo if c.completo),
                total=len(dias),
                minimo=sum(minimos) / len(dias),
            )
    return salida


def exactos(cobertura: dict[str, Cobertura]) -> dict[str, float]:
    """Valores que se pueden dar como total exacto."""
    return {k: c.minimo for k, c in cobertura.items() if c.completo and c.minimo is not None}


def describir(
    c: Optional[Cobertura], unidad: str, *, singular: str = "alimento", plural: str = "alimentos"
) -> str:
    """«900 mg», «al menos 900 mg (faltan 2 alimentos)» o «sin datos»."""
    if c is None or c.minimo is None:
        return "sin datos"
    valor = f"{c.minimo:.0f} mg" if unidad == "mg" else f"{c.minimo:.1f} {unidad}"
    if c.completo:
        return valor
    falta = f"falta 1 {singular}" if c.faltan == 1 else f"faltan {c.faltan} {plural}"
    return f"al menos {valor} ({falta})"
