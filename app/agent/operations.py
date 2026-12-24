"""Esquema de operaciones que el modelo puede proponer.

Validación estricta con Pydantic. No ejecuta: solo valida forma.
La ejecución la hace el bucle conversacional en app/agent/loop.py.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator

from app.core.catalogo import id_unico, por_100
from app.estimation.motor import MAX_INGREDIENTES, IngredienteMencionado
from app.models.domain import Alimento, Unidad, ValorExtra, validar_unidad_base
from app.models.nutrientes import CAMPOS_EXTRA_POR_100, sal_g_a_sodio_mg


class _BaseOp(BaseModel):
    model_config = {"extra": "forbid"}


class AgregarItemOp(_BaseOp):
    tipo: Literal["agregar_item"]
    alimento_id: str = Field(min_length=1)
    cantidad: float = Field(gt=0.0, le=10000.0)
    unidad: Unidad = Unidad.G
    etiqueta: Optional[str] = Field(default=None, max_length=40)
    fecha: Optional[str] = None


class AgregarRecetaOp(_BaseOp):
    tipo: Literal["agregar_receta"]
    receta_id: str = Field(min_length=1)
    cantidad: float = Field(gt=0.0, le=1000.0)
    unidad: Unidad = Unidad.PORCION
    etiqueta: Optional[str] = Field(default=None, max_length=40)
    fecha: Optional[str] = None


class EliminarItemOp(_BaseOp):
    tipo: Literal["eliminar_item"]
    indice: int = Field(ge=1, le=1000)
    fecha: Optional[str] = None

class EditarItemOp(_BaseOp):
    tipo: Literal["editar_item"]
    indice: int = Field(ge=1, le=1000)
    cantidad: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    unidad: Optional[Unidad] = None
    etiqueta: Optional[str] = Field(default=None, max_length=40)
    fecha: Optional[str] = None

    def model_post_init(self, __context) -> None:  # type: ignore[override]
        if self.cantidad is None and self.unidad is None and self.etiqueta is None:
            raise ValueError(
                "editar_item requiere al menos uno de: cantidad, unidad, etiqueta."
            )
        


class ConsultarTotalesOp(_BaseOp):
    tipo: Literal["consultar_totales"]
    fecha: Optional[str] = None


class ListarItemsOp(_BaseOp):
    tipo: Literal["listar_items"]
    fecha: Optional[str] = None


class ConsultarAlimentosOp(_BaseOp):
    tipo: Literal["consultar_alimentos"]
    texto: str = Field(min_length=1, max_length=80)

class AltaAlimentoOp(_BaseOp):
    tipo: Literal["alta_alimento"]
    # Opcional: si el modelo no lo da, la app lo genera a partir del nombre.
    id: Optional[str] = Field(default=None, max_length=80)
    nombre: str = Field(min_length=1, max_length=120)
    marca: Optional[str] = Field(default=None, max_length=120)
    unidad_base: Unidad = Unidad.G
    # Si se indica, los nutrientes vienen medidos para esta cantidad (g/ml)
    # y la app los convierte a 100; el modelo nunca hace la cuenta.
    cantidad_referencia: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    peso_referencia_g: Optional[float] = Field(default=None, gt=0.0, le=5000.0)
    kcal_por_100: Optional[float] = Field(default=None, ge=0.0, le=2000.0)
    proteina_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    grasa_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    carbo_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=200.0)
    # Sal o sodio, según lo que diga el usuario; la app convierte la sal.
    sal_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    sodio_mg_por_100: Optional[float] = Field(default=None, ge=0.0, le=60000.0)
    potasio_mg_por_100: Optional[float] = Field(default=None, ge=0.0, le=60000.0)
    fosforo_mg_por_100: Optional[float] = Field(default=None, ge=0.0, le=60000.0)
    fibra_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    azucares_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    grasa_saturada_g_por_100: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    fuente: Optional[str] = Field(default=None, max_length=200)
    notas: Optional[str] = Field(default=None, max_length=1000)
    extras: dict[str, ValorExtra] = Field(default_factory=dict)

    @field_validator("unidad_base")
    @classmethod
    def _check_unidad_base(cls, v: Unidad) -> Unidad:
        return validar_unidad_base(v)

    def a_alimento(self, ids_existentes: Iterable[str]) -> Alimento:
        """Construye el Alimento a guardar.

        Genera el id si falta (sin pisar uno existente) y convierte los
        nutrientes a 100 g/ml si vienen para ``cantidad_referencia``.
        """
        id_ = (self.id or "").strip() or id_unico(
            self.nombre, ids_existentes, respaldo="alimento"
        )
        cantidad = self.cantidad_referencia

        def normalizar(valor: Optional[float]) -> Optional[float]:
            return valor if cantidad is None else por_100(valor, cantidad)

        extras = {c: normalizar(getattr(self, c)) for c in CAMPOS_EXTRA_POR_100}
        if extras["sodio_mg_por_100"] is None:
            extras["sodio_mg_por_100"] = normalizar(sal_g_a_sodio_mg(self.sal_g_por_100))

        return Alimento(
            id=id_,
            nombre=self.nombre,
            marca=self.marca,
            unidad_base=self.unidad_base,
            peso_referencia_g=self.peso_referencia_g,
            kcal_por_100=normalizar(self.kcal_por_100),
            proteina_g_por_100=normalizar(self.proteina_g_por_100),
            grasa_g_por_100=normalizar(self.grasa_g_por_100),
            carbo_g_por_100=normalizar(self.carbo_g_por_100),
            **extras,
            fuente=self.fuente,
            notas=self.notas,
            extras=self.extras,
        )


class RegistrarActividadOp(_BaseOp):
    tipo: Literal["registrar_actividad"]
    horas_trabajo: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    horas_de_pie: Optional[float] = Field(default=None, ge=0.0, le=24.0)
    pasos: Optional[int] = Field(default=None, ge=0, le=100000)
    gimnasio: Optional[bool] = None
    gimnasio_duracion_min: Optional[int] = Field(default=None, ge=0, le=600)
    tipo_entrenamiento: Optional[str] = Field(default=None, max_length=120)
    otros_deportes: Optional[str] = Field(default=None, max_length=200)
    notas: Optional[str] = Field(default=None, max_length=1000)
    fecha: Optional[str] = None

    def model_post_init(self, __context) -> None:  # type: ignore[override]
        if not any(
            v is not None
            for v in (
                self.horas_trabajo,
                self.horas_de_pie,
                self.pasos,
                self.gimnasio,
                self.gimnasio_duracion_min,
                self.tipo_entrenamiento,
                self.otros_deportes,
                self.notas,
            )
        ):
            raise ValueError(
                "registrar_actividad requiere al menos un campo de actividad."
            )

class ResponderOp(_BaseOp):
    tipo: Literal["responder"]
    mensaje: str = Field(min_length=1, max_length=2000)


class BuscarAlimentoOp(_BaseOp):
    """Busca un alimento en internet (Open Food Facts).

    La app hace la consulta y muestra opciones con su fuente; el usuario
    elige cuál guardar. El modelo nunca escribe los valores nutricionales.
    """

    tipo: Literal["buscar_alimento"]
    consulta: str = Field(min_length=1, max_length=80)
    # Nombre en inglés para USDA; si falta, la app lo traduce.
    consulta_en: Optional[str] = Field(default=None, max_length=80)
    # Solo si el usuario pide expresamente buscar en la web o en Google.
    en_la_web: bool = False
    # Cuánto dijo que comió ("188 g de huevos revueltos"): tras guardar el
    # alimento, la app ofrece registrar esa cantidad sin volver a preguntar.
    cantidad: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    unidad: Optional[Unidad] = None


class InvestigarOp(_BaseOp):
    """Pregunta de nutrición que se responde con fuentes de la web.

    ``tema`` obliga al modelo a clasificar la pregunta; fuera de estos temas
    debe usar «responder» para declinar.
    """

    tipo: Literal["investigar"]
    pregunta: str = Field(min_length=3, max_length=200)
    tema: Literal["nutricion", "alimento", "actividad", "salud", "receta"] = "nutricion"
    # Palabras clave en inglés para la literatura médica.
    consulta_en: Optional[str] = Field(default=None, max_length=120)
    # Lo elige el usuario en el chat, no el modelo.
    modo: Literal["auto", "web", "profundo"] = "auto"


class BuscarRecetaWebOp(_BaseOp):
    """Busca una receta en la web y la propone; solo se guarda si el usuario quiere."""

    tipo: Literal["buscar_receta_web"]
    consulta: str = Field(min_length=2, max_length=100)


class EstimarComidaOp(_BaseOp):
    """Descompone una comida sin datos en ingredientes; la app calcula.

    El modelo nunca escribe calorías ni gramos supuestos: solo lo que dijo el
    usuario. Nada se guarda hasta que el usuario confirma la tarjeta.
    """

    tipo: Literal["estimar_comida"]
    plato: str = Field(min_length=1, max_length=100)
    ingredientes: list[IngredienteMencionado] = Field(min_length=1, max_length=MAX_INGREDIENTES)
    # Peso total del plato, si el usuario lo dijo ("300 g de causa").
    total_g: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    etiqueta: Optional[str] = Field(default=None, max_length=60)
    fecha: Optional[str] = None


class SugerirOp(_BaseOp):
    """Qué comer para acercarse a los objetivos del día (cálculo en la app)."""

    tipo: Literal["sugerir"]
    fecha: Optional[str] = None


Operacion = Annotated[
    Union[
        InvestigarOp,
        BuscarRecetaWebOp,
        SugerirOp,
        AgregarItemOp,
        AgregarRecetaOp,
        EliminarItemOp,
        EditarItemOp,
        ConsultarTotalesOp,
        ListarItemsOp,
        ConsultarAlimentosOp,
        AltaAlimentoOp,
        RegistrarActividadOp,
        ResponderOp,
        BuscarAlimentoOp,
        EstimarComidaOp,
    ],
    Field(discriminator="tipo"),
]

_OPERACION_ADAPTER = TypeAdapter(Operacion)


class OperacionInvalida(ValueError):
    """El JSON no encaja con ninguna operación soportada."""


def validar_operacion(raw: dict) -> Operacion:
    """Valida un dict contra el esquema de operaciones.

    Lanza OperacionInvalida con el detalle de Pydantic si no encaja.
    """
    if not isinstance(raw, dict):
        raise OperacionInvalida(f"Se esperaba un objeto, recibido {type(raw).__name__}.")
    try:
        return _OPERACION_ADAPTER.validate_python(raw)
    except ValidationError as exc:
        raise OperacionInvalida(str(exc)) from exc


def parsear_fecha(valor: Optional[str], *, hoy: Optional[date] = None) -> date:
    """Resuelve el campo `fecha` de una operación.

    - None -> hoy (o `hoy` si se pasa para tests).
    - "ayer", "hoy", "hoy -1d", "YYYY-MM-DD" -> fecha resultante.
    - Valida rango: 2000-01-01 <= fecha <= hoy + 1 día.
    - Lanza OperacionInvalida si no es parseable o está fuera de rango.
    """
    base = hoy or date.today()
    if valor is None or valor == "":
        return base
    v = valor.strip().lower()
    if v == "hoy":
        f = base
    elif v == "ayer":
        f = base - timedelta(days=1)
    elif (m := re.fullmatch(r"hoy\s*([+-])\s*(\d{1,3})\s*d", v)):
        delta = int(m.group(2))
        f = base + timedelta(days=delta if m.group(1) == "+" else -delta)
    else:
        try:
            f = date.fromisoformat(v)
        except ValueError as exc:
            raise OperacionInvalida(
                f"Fecha no parseable: {valor!r}. Usa YYYY-MM-DD, 'hoy' o 'ayer'."
            ) from exc

    if f < date(2000, 1, 1):
        raise OperacionInvalida(f"Fecha demasiado antigua: {f.isoformat()}")
    if f > base + timedelta(days=1):
        raise OperacionInvalida(f"Fecha futura no permitida: {f.isoformat()}")
    return f