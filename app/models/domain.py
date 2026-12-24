"""Modelos de dominio de NutritionAgent.

Solo estructura y validación. Sin lógica nutricional ni acceso a disco.
Los campos opcionales representan información desconocida, no cero.

El registro diario es una lista plana de items (acumulativa). No se
agrupa por desayuno/almuerzo/cena. Si en el futuro se necesita marcar
una comida concreta, se usa ItemComida.etiqueta (opcional).
"""

from __future__ import annotations

import json
from datetime import date
from enum import Enum
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator

from app.models.nutrientes import SinExtrasVacios

ValorExtra = Union[str, int, float, bool]


# --- Enums ---
class Unidad(str, Enum):
    G = "g"
    ML = "ml"
    UNIDAD = "unidad"
    PORCION = "porcion"


class Sexo(str, Enum):
    MASCULINO = "masculino"
    FEMENINO = "femenino"
    OTRO = "otro"
    NO_ESPECIFICADO = "no_especificado"


class Objetivo(str, Enum):
    PERDIDA_GRASA = "perdida_grasa"
    MANTENIMIENTO = "mantenimiento"
    GANANCIA_MUSCULAR = "ganancia_muscular"
    OTRO = "otro"


# --- Validadores reutilizables ---
def _validate_id(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("El id no puede estar vacío.")
    if "/" in value or "\\" in value:
        raise ValueError("El id no puede contener '/' ni '\\'.")
    return value.strip()


def validar_unidad_base(unidad: Unidad) -> Unidad:
    """La base de un alimento debe ser g o ml.

    ``unidad`` y ``porcion`` describen cómo se registra el consumo, no la
    base de los valores nutricionales. Un alimento con esas bases nunca se
    puede calcular, así que se rechaza al guardarlo.
    """
    if unidad not in (Unidad.G, Unidad.ML):
        raise ValueError(
            "La unidad base del alimento debe ser 'g' o 'ml'; "
            f"recibido {unidad.value!r}."
        )
    return unidad


# --- Perfil ---
class Perfil(BaseModel):
    model_config = {"extra": "forbid"}

    nombre: Optional[str] = Field(default=None, max_length=80)
    edad: int = Field(ge=1, le=120)
    peso_kg: float = Field(ge=1.0, le=500.0)
    altura_cm: float = Field(ge=50.0, le=250.0)
    sexo: Sexo = Sexo.NO_ESPECIFICADO
    unidad_peso: str = Field(default="kg", pattern="^(kg|lb)$")
    unidad_altura: str = Field(default="cm", pattern="^(cm|in)$")
    objetivo: Objetivo = Objetivo.MANTENIMIENTO


# --- Objetivos ---
class Objetivos(BaseModel):
    model_config = {"extra": "forbid"}

    peso_objetivo_kg: Optional[float] = Field(default=None, ge=1.0, le=500.0)
    kcal_diarias: Optional[float] = Field(default=None, ge=0.0, le=20000.0)
    proteina_g: Optional[float] = Field(default=None, ge=0.0, le=1000.0)
    grasa_g: Optional[float] = Field(default=None, ge=0.0, le=1000.0)
    carbohidratos_g: Optional[float] = Field(default=None, ge=0.0, le=2000.0)


# --- Actividad habitual ---
class ActividadHabitual(BaseModel):
    model_config = {"extra": "forbid"}

    tipo_trabajo: Optional[str] = Field(default=None, max_length=120)
    horas_actividad_laboral: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    tiempo_de_pie_h: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    movimiento_durante_trabajo: Optional[str] = Field(default=None, max_length=80)
    frecuencia_gimnasio_semanal: Optional[int] = Field(default=None, ge=0, le=14)
    tipo_entrenamiento: Optional[str] = Field(default=None, max_length=120)
    pasos_diarios_promedio: Optional[int] = Field(default=None, ge=0, le=100000)
    otros_deportes: Optional[str] = Field(default=None, max_length=200)

# --- Actividad del día ---
class ActividadDia(BaseModel):
    """Actividad real del día. Todos los campos son opcionales.

    Se registra en el RegistroDiario del día correspondiente. Si falta,
    el cálculo de TDEE cae a la ActividadHabitual y lo marca como PARCIAL.
    """

    model_config = {"extra": "forbid"}

    horas_trabajo: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    horas_de_pie: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    pasos: Optional[int] = Field(default=None, ge=0, le=100000)
    gimnasio: Optional[bool] = None
    gimnasio_duracion_min: Optional[int] = Field(default=None, ge=0, le=600)
    tipo_entrenamiento: Optional[str] = Field(default=None, max_length=120)
    otros_deportes: Optional[str] = Field(default=None, max_length=200)
    notas: Optional[str] = Field(default=None, max_length=1000)

# --- Alimentos ---
class Alimento(SinExtrasVacios):
    """Valores nutricionales por 100 g (o 100 ml si unidad base es ml).

    ``extras`` permite guardar datos libres (código de barras, alérgenos,
    precio, marca…) sin romper los campos que usan los cálculos. En
    Markdown se serializa como JSON de una línea.
    """

    model_config = {"extra": "forbid"}

    id: str
    nombre: str = Field(min_length=1, max_length=120)
    marca: Optional[str] = Field(default=None, max_length=120)
    unidad_base: Unidad = Unidad.G
    peso_referencia_g: Optional[float] = Field(default=None, gt=0.0, le=5000.0)
    kcal_por_100: Optional[float] = Field(default=None, ge=0.0, le=2000.0)
    proteina_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    grasa_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    carbo_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    sodio_mg_por_100: Optional[float] = Field(default=None, ge=0.0, le=60000.0)
    potasio_mg_por_100: Optional[float] = Field(default=None, ge=0.0, le=60000.0)
    fosforo_mg_por_100: Optional[float] = Field(default=None, ge=0.0, le=60000.0)
    fibra_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    azucares_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    grasa_saturada_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    fuente: Optional[str] = Field(default=None, max_length=200)
    notas: Optional[str] = Field(default=None, max_length=1000)
    extras: dict[str, ValorExtra] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _check_id(cls, v: str) -> str:
        return _validate_id(v)

    @field_validator("extras", mode="before")
    @classmethod
    def _parse_extras(cls, v: Any) -> dict[str, ValorExtra]:
        if v is None:
            return {}
        if isinstance(v, str):
            texto = v.strip()
            if not texto:
                return {}
            try:
                v = json.loads(texto)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    "extras debe ser un objeto JSON de valores simples."
                ) from exc
        if not isinstance(v, dict):
            raise ValueError("extras debe ser un objeto (clave: valor).")
        limpio: dict[str, ValorExtra] = {}
        for clave, valor in v.items():
            if not isinstance(clave, str) or not clave.strip():
                raise ValueError("Las claves de extras no pueden estar vacías.")
            if valor is not None and not isinstance(valor, (str, int, float, bool)):
                raise ValueError(
                    f"El valor de extras[{clave!r}] debe ser texto, número o booleano."
                )
            if valor is not None:
                limpio[clave.strip()] = valor
        return limpio


# --- Recetas ---
class IngredienteReceta(BaseModel):
    model_config = {"extra": "forbid"}

    alimento_id: str
    cantidad: float = Field(gt=0.0, le=10000.0)
    unidad: Unidad = Unidad.G
    # Rango de una cantidad estimada, en la misma unidad.
    cantidad_min: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    cantidad_max: Optional[float] = Field(default=None, gt=0.0, le=10000.0)

    @field_validator("alimento_id")
    @classmethod
    def _check_alimento_id(cls, v: str) -> str:
        return _validate_id(v)


class Receta(BaseModel):
    model_config = {"extra": "forbid"}

    id: str
    nombre: str = Field(min_length=1, max_length=120)
    ingredientes: list[IngredienteReceta] = Field(default_factory=list)
    rendimiento_porciones: float = Field(default=1.0, gt=0.0, le=1000.0)
    notas: Optional[str] = Field(default=None, max_length=1000)
    # «estimacion»: las cantidades se estimaron, no se pesaron.
    # «importada»: viene de un texto, enlace, foto o archivo del usuario.
    origen: Optional[Literal["estimacion", "importada"]] = None
    confianza: Optional[Literal["alta", "media", "baja"]] = None
    url: Optional[str] = Field(default=None, max_length=2000, pattern=r"^https?://\S+$")
    pasos: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list, max_length=60
    )
    # Ingredientes de la receta que no entran en el cálculo. Los «al gusto» son
    # condimentos: solo dejan incompletos los minerales, no las calorías.
    sin_contar: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        default_factory=list, max_length=60
    )
    al_gusto: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        default_factory=list, max_length=60
    )

    @field_validator("id")
    @classmethod
    def _check_id(cls, v: str) -> str:
        return _validate_id(v)


# --- Registro diario ---
class ItemComida(BaseModel):
    """Un item de consumo: referencia a alimento o receta + cantidad.

    Exactamente uno de alimento_id o receta_id debe estar presente.
    `etiqueta` es opcional y sirve solo para anotaciones humanas
    (por ejemplo 'desayuno', 'post-entreno'). No se usa en cálculos.
    """

    model_config = {"extra": "forbid"}

    alimento_id: Optional[str] = None
    receta_id: Optional[str] = None
    cantidad: float = Field(gt=0.0, le=10000.0)
    unidad: Unidad = Unidad.G
    etiqueta: Optional[str] = Field(default=None, max_length=40)

    @field_validator("alimento_id", "receta_id")
    @classmethod
    def _check_ref(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return _validate_id(v)

    def model_post_init(self, __context) -> None:  # type: ignore[override]
        if (self.alimento_id is None) == (self.receta_id is None):
            raise ValueError(
                "Debe especificarse exactamente uno de alimento_id o receta_id."
            )


class RegistroDiario(BaseModel):
    model_config = {"extra": "forbid"}

    fecha: date
    items: list[ItemComida] = Field(default_factory=list)
    actividad: Optional[ActividadHabitual] = None
    actividad_dia: Optional[ActividadDia] = None
    observaciones: Optional[str] = Field(default=None, max_length=2000)