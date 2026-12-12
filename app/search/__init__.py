"""Búsqueda de datos nutricionales fuera de la bóveda.

Solo se usa cuando el usuario lo pide (botón «Buscar en internet» o el
asistente). Fuentes, de más a menos fiable:

- USDA FoodData Central: alimentos genéricos (dominio público).
- Open Food Facts: productos envasados (base abierta).
- Web con Tavily: valores extraídos por IA y verificados contra el texto de
  la página; solo cuando el usuario lo pide y tiene su propia clave.
"""

from app.search.agregador import BuscadorAlimentos, OpcionesBusqueda, ResultadoBusqueda
from app.search.base import BusquedaError, CandidatoAlimento
from app.search.openfoodfacts import buscar_en_open_food_facts

__all__ = [
    "BuscadorAlimentos",
    "BusquedaError",
    "CandidatoAlimento",
    "OpcionesBusqueda",
    "ResultadoBusqueda",
    "buscar_en_open_food_facts",
]
