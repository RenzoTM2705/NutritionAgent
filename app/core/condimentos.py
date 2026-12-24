"""Condimentos que una receta deja «al gusto».

Sin cantidad no se conocen sus minerales (la sal decide el sodio), pero sus
calorías son insignificantes: no deben dejar la receta entera sin kcal.
"""

from __future__ import annotations

from app.core.texto import raices

_CONDIMENTOS = raices(
    "sal pimienta comino oregano laurel perejil culantro cilantro hierbabuena huacatay "
    "tomillo romero albahaca canela clavo curcuma palillo especia especias condimento "
    "condimentos hierbas nuez moscada paprika curry anis eneldo menta agua hielo vainilla"
)
_MATICES = raices(
    "gusto necesaria cantidad molido molida fresco fresca seco seca negra blanca olor polvo "
    "hoja hojas rama ramas ramita pizca marina gruesa fina yodada mesa surtidas finas olorosa "
    "entera picado picada fria tibia caliente hervida mineral esencia extracto"
)


def es_condimento(nombre: str) -> bool:
    palabras = raices(nombre)
    return bool(palabras & _CONDIMENTOS) and palabras <= _CONDIMENTOS | _MATICES
