"""Ayudas para dar de alta alimentos y recetas desde formularios simples.

- El usuario solo escribe el nombre; el id interno se deriva de él y no
  cambia aunque el nombre se edite después, para que registros y recetas
  sigan apuntando al mismo alimento.
- El usuario puede dar los valores nutricionales para la cantidad que
  tenga a mano (una etiqueta "por 30 g", por ejemplo); la bóveda los guarda
  siempre por 100 g o 100 ml, que es lo que usa el motor nutricional.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

LARGO_MAXIMO = 60


def slug(texto: str) -> str:
    """Mismo criterio que ``slug`` en desktop/src/utils.js.

    Minúsculas, sin tildes, cualquier otro signo pasa a guion y como máximo
    60 caracteres.
    """
    base = unicodedata.normalize("NFD", texto.lower())
    sin_tildes = "".join(c for c in base if unicodedata.category(c) != "Mn")
    limpio = re.sub(r"[^a-z0-9]+", "-", sin_tildes).strip("-")
    return limpio[:LARGO_MAXIMO].strip("-")


def id_unico(nombre: str, existentes: Iterable[str], *, respaldo: str = "item") -> str:
    """Devuelve un id libre a partir del nombre.

    Si ``arroz`` ya existe, prueba ``arroz-2``, ``arroz-3``… Si el nombre no
    deja ningún carácter válido (por ejemplo, solo emojis), usa ``respaldo``.
    """
    usados = set(existentes)
    base = slug(nombre) or respaldo
    if base not in usados:
        return base
    n = 2
    while True:
        sufijo = f"-{n}"
        candidato = f"{base[: LARGO_MAXIMO - len(sufijo)].rstrip('-')}{sufijo}"
        if candidato not in usados:
            return candidato
        n += 1


def por_100(valor: float | None, cantidad: float) -> float | None:
    """Convierte un valor medido en ``cantidad`` g/ml a su valor por 100.

    ``None`` sigue siendo ``None``: un nutriente desconocido nunca pasa a 0.
    """
    if valor is None:
        return None
    if cantidad <= 0:
        raise ValueError("La cantidad de referencia debe ser mayor que 0.")
    return valor * 100.0 / cantidad
