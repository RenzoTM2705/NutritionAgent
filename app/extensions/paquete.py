"""Formato ``.nutriext``: un ZIP con cuatro JSON y nada más.

Un paquete solo aporta datos: límites, preguntas y textos. La app decide qué
hace con ellos. Todo se lee en memoria, nunca se extrae a disco, y cualquier
archivo, clave u operador que no esté en esta lista se rechaza.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import date
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from app import __version__

FORMATO = 1
EXTENSION = ".nutriext"
MAX_PAQUETE = 1024 * 1024
MAX_JSON = 512 * 1024
ARCHIVOS = ("manifiesto.json", "reglas.json", "textos.json", "fuentes.json")
# SHA-256 de los paquetes publicados por el proyecto. Los demás se avisan.
OFICIALES: frozenset[str] = frozenset()

Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,59}$")]
Version = Annotated[str, StringConstraints(pattern=r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")]
Linea = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Palabra = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
Numero = Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]
Metrica = Literal[
    "kcal", "proteina_g", "grasa_g", "carbo_g", "sodio_mg", "potasio_mg",
    "fosforo_mg", "fibra_g", "azucares_g", "grasa_saturada_g",
]
# Lo que se anota en Salud, y sobre qué periodo se mira.
PERIODO_HABITO = {
    "agua_ml": "dia", "cafeina_mg": "dia", "alcohol_bebidas": "dia",
    "ejercicio_min": "semana", "fuerza_sesiones": "semana",
    "presion_sistolica": "lectura", "presion_diastolica": "lectura",
}
Habito = Literal[
    "agua_ml", "cafeina_mg", "alcohol_bebidas", "ejercicio_min", "fuerza_sesiones",
    "presion_sistolica", "presion_diastolica",
]


class ExtensionError(ValueError):
    """El paquete no es válido. El mensaje se muestra al usuario."""


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Manifiesto(_Estricto):
    formato: Literal[1]
    id: Id
    nombre: Linea
    version: Version
    app_minima: Version
    descripcion: Texto
    autor: Linea
    # Se muestra antes de activar: para quién es y qué no hace.
    alcance: Texto
    # Trata una condición de salud: exige aceptar el aviso y abre la vista Salud.
    salud: bool = False
    revisado_por: Optional[Linea] = None
    revisado_en: Optional[Annotated[date, Field(strict=False)]] = None

    @model_validator(mode="after")
    def _nombre_de_archivo(self) -> "Manifiesto":
        if re.fullmatch(r"con|prn|aux|nul|(com|lpt)\d", self.id):
            raise ValueError("Windows no admite ese identificador.")
        return self


class Condicion(_Estricto):
    """``dato`` es del perfil o la respuesta a una pregunta (``respuesta:id``)."""

    dato: Annotated[str, StringConstraints(pattern=r"^(edad|peso_kg|sexo|respuesta:[a-z0-9_-]{1,60})$")]
    operador: Literal["igual", "distinto", "desde", "hasta", "sin_respuesta"]
    valor: Optional[Union[bool, float, Linea]] = None

    @model_validator(mode="after")
    def _comparable(self) -> "Condicion":
        if self.operador == "sin_respuesta":
            if self.valor is not None or not self.dato.startswith("respuesta:"):
                raise ValueError("«sin_respuesta» solo se usa con una pregunta y sin valor.")
            return self
        if self.valor is None:
            raise ValueError(f"La condición sobre «{self.dato}» necesita un valor.")
        numero = isinstance(self.valor, float) and not isinstance(self.valor, bool)
        if (self.operador in ("desde", "hasta") or self.dato in ("edad", "peso_kg")) and not numero:
            raise ValueError(f"La condición sobre «{self.dato}» necesita un número.")
        return self


class Limite(_Estricto):
    """Una cifra fija o por kg de peso, o la que responda el usuario.

    Si hay respuesta, manda sobre la cifra del paquete. Sin ninguna de las
    dos, la regla no pone meta.
    """

    valor: Optional[Numero] = None
    por_kg: bool = False
    # Pregunta con el peso que se usa en lugar del peso del perfil, si se respondió.
    peso: Optional[Id] = None
    respuesta: Optional[Id] = None

    @model_validator(mode="after")
    def _alguno(self) -> "Limite":
        if self.valor is None and self.respuesta is None:
            raise ValueError("Un límite necesita «valor», «respuesta» o ambos.")
        if self.peso is not None and not (self.por_kg and self.valor is not None):
            raise ValueError("«peso» solo tiene sentido en una cifra por kg.")
        return self


class _Regla(_Estricto):
    id: Id
    texto: Id
    fuente: Id
    cuando: list[Condicion] = Field(default_factory=list, max_length=10)


class ReglaLimite(_Regla):
    tipo: Literal["maximo", "minimo", "rango"]
    metrica: Union[Metrica, Habito]
    por: Literal["dia", "porcion", "semana", "lectura"] = "dia"
    minimo: Optional[Limite] = None
    maximo: Optional[Limite] = None

    @model_validator(mode="after")
    def _extremos(self) -> "ReglaLimite":
        periodo = PERIODO_HABITO.get(self.metrica)
        if self.por not in ((periodo,) if periodo else ("dia", "porcion")):
            raise ValueError(f"La regla «{self.id}» no se puede medir por «{self.por}».")
        esperados = {"maximo": (False, True), "minimo": (True, False), "rango": (True, True)}
        if (self.minimo is not None, self.maximo is not None) != esperados[self.tipo]:
            raise ValueError(f"La regla «{self.id}» no lleva los extremos de su tipo.")
        a, b = self.minimo, self.maximo
        if a and b and a.valor is not None and b.valor is not None:
            if a.por_kg == b.por_kg and a.valor > b.valor:
                raise ValueError(f"En la regla «{self.id}» el mínimo supera al máximo.")
        return self


class ReglaAlimento(_Regla):
    """Alimentos a evitar, o que merecen un aviso, reconocidos por su nombre."""

    tipo: Literal["evitar", "avisar"]
    alimentos: list[Palabra] = Field(min_length=1, max_length=200)
    salvo: list[Palabra] = Field(default_factory=list, max_length=100)


class ReglaInformar(_Regla):
    """Muestra cuánto hay, sin juzgarlo: ni anima ni advierte."""

    tipo: Literal["informar"]
    metrica: Habito
    referencia: Optional[Id] = None  # pregunta con la cifra del médico


class ReglaTema(_Regla):
    """Texto que se muestra en el chat cuando el usuario menciona un tema."""

    tipo: Literal["tema"]
    palabras: list[Palabra] = Field(min_length=1, max_length=60)


class ReglaPregunta(_Estricto):
    """Dato que solo sabe el usuario. La respuesta no sale de su equipo."""

    tipo: Literal["preguntar"]
    id: Id
    texto: Id
    ayuda: Optional[Id] = None
    respuesta: Literal["si_no", "numero", "opcion", "fecha"]
    opciones: list[Linea] = Field(default_factory=list, max_length=12)
    unidad: Optional[Annotated[str, StringConstraints(max_length=20)]] = None
    minimo: Optional[Numero] = None
    maximo: Optional[Numero] = None

    @model_validator(mode="after")
    def _coherente(self) -> "ReglaPregunta":
        if (self.respuesta == "opcion") != (len(self.opciones) >= 2):
            raise ValueError(f"La pregunta «{self.id}» no cuadra con sus opciones.")
        if self.minimo is not None and self.maximo is not None and self.minimo > self.maximo:
            raise ValueError(f"En la pregunta «{self.id}» el mínimo supera al máximo.")
        return self

    def validar(self, valor: Any) -> Union[bool, float, str]:
        if self.respuesta == "si_no" and isinstance(valor, bool):
            return valor
        if self.respuesta == "opcion" and valor in self.opciones:
            return str(valor)
        if self.respuesta == "numero" and isinstance(valor, (int, float)) and not isinstance(valor, bool):
            bajo, alto = self.minimo or 0, 100_000 if self.maximo is None else self.maximo
            if bajo <= valor <= alto:
                return float(valor)
            raise ExtensionError(f"Escribe un número entre {bajo:g} y {alto:g}.")
        if self.respuesta == "fecha" and isinstance(valor, str):
            try:
                return date.fromisoformat(valor).isoformat()
            except ValueError as exc:
                raise ExtensionError("Escribe una fecha válida.") from exc
        raise ExtensionError("La respuesta no corresponde a la pregunta.")


Regla = Annotated[
    Union[ReglaLimite, ReglaAlimento, ReglaInformar, ReglaTema, ReglaPregunta], Field(discriminator="tipo")
]


class _Reglas(_Estricto):
    reglas: list[Regla] = Field(min_length=1, max_length=100)


class Apartado(_Estricto):
    titulo: Linea
    texto: Texto
    fuente: Id


class Textos(_Estricto):
    mensajes: dict[Id, Texto] = Field(max_length=200)
    guia: list[Apartado] = Field(default_factory=list, max_length=60)


class FuenteCitada(_Estricto):
    id: Id
    titulo: Linea
    url: Annotated[str, StringConstraints(pattern=r"^https://[^\s\"'<>\\]{4,400}$")]
    anio: Annotated[int, Field(ge=1950, le=2100)]


class _Fuentes(_Estricto):
    fuentes: list[FuenteCitada] = Field(min_length=1, max_length=100)


class Paquete(BaseModel):
    """Paquete ya comprobado: todas sus referencias internas existen."""

    model_config = ConfigDict(frozen=True)

    manifiesto: Manifiesto
    reglas: list[Regla]
    textos: Textos
    fuentes: dict[str, FuenteCitada]
    sha256: str

    @property
    def id(self) -> str:
        return self.manifiesto.id

    @property
    def oficial(self) -> bool:
        return self.sha256 in OFICIALES

    @property
    def preguntas(self) -> dict[str, ReglaPregunta]:
        return {r.id: r for r in self.reglas if isinstance(r, ReglaPregunta)}


def version(texto: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", texto)[:3])


# --- lectura ----------------------------------------------------------------
def leer_paquete(contenido: bytes) -> Paquete:
    """Comprueba un ``.nutriext`` completo. Lanza ``ExtensionError``."""
    if len(contenido) > MAX_PAQUETE:
        raise ExtensionError("El paquete es demasiado grande (máximo 1 MB).")
    datos = _leer_zip(contenido)
    # Primero la versión: un formato futuro fallaría con un error confuso.
    formato = datos["manifiesto.json"].get("formato")
    if type(formato) is int and formato > FORMATO:
        raise ExtensionError("Esta extensión necesita una versión más nueva de NutritionAgent.")
    manifiesto = _validar(Manifiesto, datos, "manifiesto.json")
    if version(manifiesto.app_minima) > version(__version__):
        raise ExtensionError(
            f"Esta extensión necesita NutritionAgent {manifiesto.app_minima} o posterior; "
            f"tienes la {__version__}."
        )
    reglas = _validar(_Reglas, datos, "reglas.json").reglas
    textos = _validar(Textos, datos, "textos.json")
    fuentes = _validar(_Fuentes, datos, "fuentes.json").fuentes
    _comprobar_referencias(reglas, textos, fuentes)
    return Paquete(
        manifiesto=manifiesto,
        reglas=reglas,
        textos=textos,
        fuentes={f.id: f for f in fuentes},
        sha256=hashlib.sha256(contenido).hexdigest(),
    )


def _leer_zip(contenido: bytes) -> dict[str, dict[str, Any]]:
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            infos = z.infolist()
            # Lista cerrada: descarta también rutas «../», carpetas y duplicados.
            if sorted(i.filename for i in infos) != sorted(ARCHIVOS):
                raise ExtensionError(
                    "El paquete debe contener solo " + ", ".join(ARCHIVOS) + "."
                )
            salida = {}
            for info in infos:
                if info.flag_bits & 0x1 or info.compress_type not in (
                    zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED,
                ):
                    raise ExtensionError("El paquete está cifrado o usa una compresión no admitida.")
                with z.open(info) as fh:
                    # El tamaño declarado puede mentir: se corta al leer.
                    crudo = fh.read(MAX_JSON + 1)
                if len(crudo) > MAX_JSON:
                    raise ExtensionError(f"«{info.filename}» es demasiado grande.")
                salida[info.filename] = _leer_json(info.filename, crudo)
            return salida
    except ExtensionError:
        raise
    except Exception as exc:  # zipfile lanza muchos tipos ante un archivo roto
        raise ExtensionError("El archivo no es una extensión válida o está dañado.") from exc


def _leer_json(nombre: str, crudo: bytes) -> dict[str, Any]:
    def sin_repetir(pares: list[tuple[str, Any]]) -> dict[str, Any]:
        d = dict(pares)
        if len(d) != len(pares):
            raise ValueError("clave repetida")
        return d

    def rechazar(valor: str) -> None:
        raise ValueError(f"número no admitido: {valor}")

    try:
        datos = json.loads(
            crudo.decode("utf-8"), object_pairs_hook=sin_repetir, parse_constant=rechazar
        )
    except (ValueError, RecursionError) as exc:
        raise ExtensionError(f"«{nombre}» no es un JSON válido ({str(exc)[:120]}).") from exc
    if not isinstance(datos, dict):
        raise ExtensionError(f"«{nombre}» debe ser un objeto JSON.")
    return datos


def _validar(modelo: type[BaseModel], datos: dict[str, dict[str, Any]], nombre: str) -> Any:
    try:
        return modelo.model_validate(datos[nombre])
    except ValidationError as exc:
        e = exc.errors()[0]
        donde = ".".join(str(p) for p in e["loc"])[:120]
        raise ExtensionError(f"«{nombre}» no es válido en «{donde}»: {e['msg']}") from exc


def _comprobar_referencias(
    reglas: list[Any], textos: Textos, fuentes: list[FuenteCitada]
) -> None:
    ids = [r.id for r in reglas]
    if len(set(ids)) != len(ids):
        raise ExtensionError("Hay reglas con el mismo «id».")
    citadas = {f.id for f in fuentes}
    if len(citadas) != len(fuentes):
        raise ExtensionError("Hay fuentes con el mismo «id».")
    preguntas = {r.id: r for r in reglas if isinstance(r, ReglaPregunta)}

    def existe(ok: bool, que: str, nombre: str) -> None:
        if not ok:
            raise ExtensionError(f"Falta {que} «{nombre}».")

    def numerica(clave: str) -> None:
        existe(clave in preguntas, "la pregunta", clave)
        if preguntas[clave].respuesta != "numero":
            raise ExtensionError(f"La pregunta «{clave}» no es numérica.")

    for a in textos.guia:
        existe(a.fuente in citadas, "la fuente", a.fuente)
    for r in reglas:
        existe(r.texto in textos.mensajes, "el texto", r.texto)
        if isinstance(r, ReglaPregunta):
            existe(r.ayuda is None or r.ayuda in textos.mensajes, "el texto", str(r.ayuda))
            continue
        existe(r.fuente in citadas, "la fuente", r.fuente)
        for c in r.cuando:
            if c.dato.startswith("respuesta:"):
                clave = c.dato.partition(":")[2]
                existe(clave in preguntas, "la pregunta", clave)
                if c.operador in ("igual", "distinto"):
                    try:
                        preguntas[clave].validar(c.valor)
                    except ExtensionError as exc:
                        raise ExtensionError(
                            f"La regla «{r.id}» compara «{clave}» con una respuesta imposible."
                        ) from exc
                elif c.operador != "sin_respuesta":
                    numerica(clave)
        if isinstance(r, ReglaInformar) and r.referencia:
            numerica(r.referencia)
        if isinstance(r, ReglaLimite):
            for limite in (r.minimo, r.maximo):
                for clave in (limite.respuesta, limite.peso) if limite else ():
                    if clave:
                        numerica(clave)
