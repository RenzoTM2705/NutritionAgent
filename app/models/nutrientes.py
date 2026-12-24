"""Nutrientes adicionales a kcal y macros: catálogo único.

Todos son opcionales. No intervienen en la ``Fuente`` de un resultado, que
sigue dependiendo solo de kcal, proteína, grasa y carbohidratos. En disco
solo se escriben los que tienen valor, así un archivo sin estos datos queda
exactamente igual que antes de que existieran.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from pydantic import BaseModel, model_serializer


@dataclass(frozen=True)
class NutrienteExtra:
    campo: str  # nombre en Nutrientes; en Alimento lleva el sufijo _por_100
    etiqueta: str
    unidad: str
    maximo_por_100: float  # la sal pura tiene unos 39 000 mg de sodio

    @property
    def campo_por_100(self) -> str:
        return f"{self.campo}_por_100"


NUTRIENTES_EXTRA: tuple[NutrienteExtra, ...] = (
    NutrienteExtra("sodio_mg", "Sodio", "mg", 60000.0),
    NutrienteExtra("potasio_mg", "Potasio", "mg", 60000.0),
    NutrienteExtra("fosforo_mg", "Fósforo", "mg", 60000.0),
    NutrienteExtra("fibra_g", "Fibra", "g", 100.0),
    NutrienteExtra("azucares_g", "Azúcares", "g", 100.0),
    NutrienteExtra("grasa_saturada_g", "Grasa saturada", "g", 100.0),
)

CAMPOS_EXTRA = tuple(n.campo for n in NUTRIENTES_EXTRA)
CAMPOS_EXTRA_POR_100 = tuple(n.campo_por_100 for n in NUTRIENTES_EXTRA)

# La sal es un 40 % sodio: sal = sodio × 2,5 (Reglamento UE 1169/2011).
SAL_POR_SODIO = 2.5


def sal_g_a_sodio_mg(sal_g: Optional[float]) -> Optional[float]:
    """Sal en gramos a sodio en miligramos. Lo desconocido sigue desconocido."""
    return None if sal_g is None else sal_g / SAL_POR_SODIO * 1000.0


def g_a_mg(gramos: Optional[float]) -> Optional[float]:
    return None if gramos is None else gramos * 1000.0


class SinExtrasVacios(BaseModel):
    """Omite al serializar los nutrientes adicionales sin valor.

    Una versión anterior rechaza campos que no conoce; omitirlos mantiene
    legibles para ella los archivos que no usan estos datos.
    """

    @model_serializer(mode="wrap")
    def _serializar(self, handler: Any) -> dict[str, Any]:
        datos = handler(self)
        for campo in (*CAMPOS_EXTRA, *CAMPOS_EXTRA_POR_100):
            if campo in datos and datos[campo] is None:
                del datos[campo]
        if "cobertura" in datos and not datos["cobertura"]:
            del datos["cobertura"]
        return datos
