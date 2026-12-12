"""Búsqueda de datos nutricionales fuera de la bóveda.

Solo se usa cuando el usuario lo pide (botón «Buscar en internet» o el
asistente). Lo único que sale del equipo es el texto buscado.
"""

from app.search.openfoodfacts import (
    BusquedaError,
    CandidatoAlimento,
    buscar_en_open_food_facts,
)

__all__ = ["BusquedaError", "CandidatoAlimento", "buscar_en_open_food_facts"]
