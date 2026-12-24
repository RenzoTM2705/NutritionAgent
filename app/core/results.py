"""Tipos de resultado del motor nutricional.

Reglas:
- Los nutrientes desconocidos son None, nunca 0.
- `fuente` indica la procedencia del resultado.
- `notas` explica por qué un resultado es parcial o desconocido.
- Todos los modelos son estrictos (extra="forbid").
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.domain import Unidad
from app.models.nutrientes import SinExtrasVacios


class Fuente(str, Enum):
    CALCULADO = "calculado"
    ESTIMADO = "estimado"
    PARCIAL = "parcial"
    DESCONOCIDO = "desconocido"
    PENDIENTE = "pendiente"


class Nutrientes(SinExtrasVacios):
    model_config = {"extra": "forbid"}

    kcal: Optional[float] = Field(default=None, ge=0.0)
    proteina_g: Optional[float] = Field(default=None, ge=0.0)
    grasa_g: Optional[float] = Field(default=None, ge=0.0)
    carbo_g: Optional[float] = Field(default=None, ge=0.0)
    sodio_mg: Optional[float] = Field(default=None, ge=0.0)
    potasio_mg: Optional[float] = Field(default=None, ge=0.0)
    fosforo_mg: Optional[float] = Field(default=None, ge=0.0)
    fibra_g: Optional[float] = Field(default=None, ge=0.0)
    azucares_g: Optional[float] = Field(default=None, ge=0.0)
    grasa_saturada_g: Optional[float] = Field(default=None, ge=0.0)


class Cobertura(BaseModel):
    """Cuántos elementos conocen un nutriente y cuánto suman los conocidos."""

    model_config = {"extra": "forbid"}

    conocidos: int = Field(ge=0)
    total: int = Field(ge=0)
    # Suma de lo conocido: total exacto solo si ``completo``; si no, un mínimo.
    minimo: Optional[float] = Field(default=None, ge=0.0)

    @property
    def completo(self) -> bool:
        return self.total > 0 and self.conocidos == self.total

    @property
    def faltan(self) -> int:
        return self.total - self.conocidos


class ItemCalculado(BaseModel):
    """Resultado del cálculo de un ItemComida o de un IngredienteReceta."""

    model_config = {"extra": "forbid"}

    ref_tipo: Literal["alimento", "receta"]
    ref_id: str
    cantidad: float = Field(gt=0.0)
    unidad: Unidad
    nutrientes: Nutrientes
    # Nutrientes adicionales incompletos (receta con ingredientes sin dato):
    # suma de lo conocido. El valor exacto sigue siendo None.
    parciales: dict[str, float] = Field(default_factory=dict)
    fuente: Fuente
    notas: list[str] = Field(default_factory=list)


class RecetaCalculada(BaseModel):
    model_config = {"extra": "forbid"}

    receta_id: str
    rendimiento_porciones: float = Field(gt=0.0)
    total: Nutrientes
    por_porcion: Nutrientes
    # Cobertura de los ingredientes sobre el total de la receta.
    cobertura: dict[str, Cobertura] = Field(default_factory=dict)
    fuente: Fuente
    notas: list[str] = Field(default_factory=list)


class TotalesDia(BaseModel):
    model_config = {"extra": "forbid"}

    fecha: date
    items: list[ItemCalculado] = Field(default_factory=list)
    total: Nutrientes
    cobertura: dict[str, Cobertura] = Field(default_factory=dict)
    fuente: Fuente
    notas: list[str] = Field(default_factory=list)


class TDEEEstimado(BaseModel):
    model_config = {"extra": "forbid"}

    bmr_kcal: Optional[float] = Field(default=None, ge=0.0)
    factor_actividad: Optional[float] = Field(default=None, gt=0.0)
    tdee_kcal: Optional[float] = Field(default=None, ge=0.0)
    fuente: Fuente
    notas: list[str] = Field(default_factory=list)


class BalanceDiario(BaseModel):
    model_config = {"extra": "forbid"}

    fecha: date
    consumo_kcal: Optional[float] = Field(default=None, ge=0.0)
    gasto_kcal: Optional[float] = Field(default=None, ge=0.0)
    balance_kcal: Optional[float] = None
    fuente: Fuente
    notas: list[str] = Field(default_factory=list)