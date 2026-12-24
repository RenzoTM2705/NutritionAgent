"""Registro de capacidades: lo que la app puede hacer con su configuración actual.

Una sugerencia solo se muestra si su capacidad está disponible, y el mismo
registro decide qué operaciones puede lanzar un botón y cuáles escriben datos.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Optional

from pydantic import BaseModel, model_validator

from app.agent.operations import OperacionInvalida, validar_operacion

Destino = Literal["objetivos", "busqueda", "historial", "foto", "importar", "alimentos"]


@dataclass(frozen=True)
class Estado:
    """Lo que está configurado ahora. No comprueba la conexión: sería lento."""

    ia: bool = False
    fotos: bool = False
    web: bool = False
    literatura: bool = False
    alimentos: bool = False


@dataclass(frozen=True)
class Capacidad:
    disponible: Callable[[Estado], bool]
    # Un botón que escribe en la bóveda siempre pide confirmación.
    escribe: bool = False


def _siempre(_: Estado) -> bool:
    return True


CAPACIDADES: dict[str, Capacidad] = {
    # Operaciones: la clave es el tipo de la operación.
    "agregar_item": Capacidad(_siempre, escribe=True),
    "agregar_receta": Capacidad(_siempre, escribe=True),
    "consultar_totales": Capacidad(_siempre),
    "sugerir": Capacidad(_siempre),
    "investigar": Capacidad(lambda e: e.ia and (e.web or e.literatura)),
    "buscar_receta_web": Capacidad(lambda e: e.ia and e.web),
    "buscar_alimento": Capacidad(lambda e: e.alimentos or e.web),
    # Pantallas de la app y mensajes de ejemplo.
    "conversar": Capacidad(lambda e: e.ia),
    "foto": Capacidad(lambda e: e.ia and e.fotos),
    "importar": Capacidad(lambda e: e.ia),
    "objetivos": Capacidad(_siempre),
    "busqueda": Capacidad(_siempre),
    "historial": Capacidad(_siempre),
    "alimentos": Capacidad(_siempre),
}


class Accion(BaseModel):
    """Un botón. Lleva exactamente una cosa: operación, destino o mensaje."""

    model_config = {"extra": "forbid"}

    capacidad: str
    etiqueta: str
    # Identifica la sugerencia para no repetirla ni insistir. None si es parte
    # de la respuesta que pidió el usuario.
    clave: Optional[str] = None
    operacion: Optional[dict[str, Any]] = None
    destino: Optional[Destino] = None
    mensaje: Optional[str] = None

    @model_validator(mode="after")
    def _coherente(self) -> "Accion":
        if sum(x is not None for x in (self.operacion, self.destino, self.mensaje)) != 1:
            raise ValueError("Una acción lleva una operación, un destino o un mensaje.")
        esperada = (
            self.operacion.get("tipo") if self.operacion else self.destino or "conversar"
        )
        if self.capacidad != esperada or self.capacidad not in CAPACIDADES:
            raise ValueError(f"Capacidad no válida: {self.capacidad!r}.")
        if self.operacion is not None:
            validar_operacion(self.operacion)
        return self


def operar(tipo: str, etiqueta: str, clave: Optional[str] = None, **campos: Any) -> Accion:
    op = {"tipo": tipo, **{k: v for k, v in campos.items() if v is not None}}
    return Accion(capacidad=tipo, etiqueta=etiqueta, clave=clave, operacion=op)


def ir_a(destino: Destino, etiqueta: str, clave: Optional[str] = None) -> Accion:
    return Accion(capacidad=destino, etiqueta=etiqueta, clave=clave, destino=destino)


def decir(mensaje: str) -> Accion:
    return Accion(capacidad="conversar", etiqueta=mensaje, clave="ejemplo", mensaje=mensaje)


def disponible(capacidad: str, estado: Estado) -> bool:
    c = CAPACIDADES.get(capacidad)
    return c is not None and c.disponible(estado)


def exigir(tipo: str, estado: Estado) -> Capacidad:
    """Capacidad de una operación pedida desde un botón, o un error claro."""
    if tipo not in CAPACIDADES:
        raise OperacionInvalida(f"Un botón no puede lanzar la operación {tipo!r}.")
    if not disponible(tipo, estado):
        raise OperacionInvalida("Esa función no está disponible con tu configuración actual.")
    return CAPACIDADES[tipo]
