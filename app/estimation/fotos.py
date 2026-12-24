"""Fotos de etiquetas y de platos.

La foto se lee en memoria, se envía al modelo activo y no se guarda. De una
etiqueta salen valores que el usuario comprueba junto a la imagen; de un plato,
solo qué ingredientes se ven: una foto no permite saber los gramos.
"""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from app.estimation.motor import MAX_INGREDIENTES, IngredienteMencionado
from app.models.nutrientes import NUTRIENTES_EXTRA, g_a_mg, sal_g_a_sodio_mg
from app.prompts import cargar_prompt
from app.providers.base import Imagen, ProveedorError, admite_imagenes
from app.search.base import json_de_respuesta, numero

MAX_BYTES = 5 * 1024 * 1024
_URL_DATOS = re.compile(r"\Adata:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=\s]+)\Z")
_PROMPT_ETIQUETA = cargar_prompt("leer_etiqueta")
_PROMPT_PLATO = cargar_prompt("identificar_plato")
_KJ_POR_KCAL = 4.184


class FotoNoValida(ValueError):
    """La imagen no se puede usar; el mensaje es para el usuario."""


class Etiqueta(BaseModel):
    """Valores leídos, tal como los imprime la etiqueta, para revisar."""

    nombre: Optional[str] = None
    marca: Optional[str] = None
    unidad_base: Literal["g", "ml"] = "g"
    # Cantidad a la que se refieren los valores (100 o el tamaño de la porción).
    cantidad_referencia: Optional[float] = None
    valores: dict[str, float] = Field(default_factory=dict)
    avisos: list[str] = Field(default_factory=list)


def _formato(datos: bytes) -> Optional[str]:
    if datos.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    return None


def leer_imagen(url_datos: str) -> Imagen:
    """Comprueba tipo (por contenido) y tamaño. Lanza FotoNoValida."""
    # base64 ocupa 4/3: se corta antes de decodificar algo enorme.
    if not isinstance(url_datos, str) or len(url_datos) > MAX_BYTES * 4 // 3 + 200:
        raise FotoNoValida("La foto supera los 5 MB.")
    m = _URL_DATOS.match(url_datos)
    if m is None:
        raise FotoNoValida("Usa una foto en JPG, PNG o WebP.")
    try:
        datos = base64.b64decode("".join(m[2].split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise FotoNoValida("La foto está dañada.") from exc
    tipo = _formato(datos)
    if tipo is None:
        raise FotoNoValida("El archivo no es una foto JPG, PNG o WebP.")
    if len(datos) > MAX_BYTES:
        raise FotoNoValida("La foto supera los 5 MB.")
    return Imagen(tipo=tipo, datos=datos)


def _preguntar(proveedor: Any, prompt: str, imagen: Imagen, clave: str) -> dict[str, Any]:
    if proveedor is None or not admite_imagenes(proveedor):
        raise ProveedorError("El modelo activo no lee fotos. Elige uno con visión en Ajustes.")
    crudo = proveedor.generate(prompt, format_json=True, imagenes=[imagen])
    datos = json_de_respuesta(crudo, clave)
    if datos is None:
        raise ProveedorError("El modelo no devolvió datos legibles. Prueba con otra foto.")
    return datos


def leer_etiqueta(url_datos: str, proveedor: Any) -> Etiqueta:
    datos = _preguntar(proveedor, _PROMPT_ETIQUETA, leer_imagen(url_datos), "kcal")
    return interpretar_etiqueta(datos)


def interpretar_etiqueta(datos: dict[str, Any]) -> Etiqueta:
    """Ordena lo que leyó la IA. Las conversiones de unidad se hacen aquí."""
    avisos: list[str] = []
    valores: dict[str, float] = {}

    kcal = numero(datos.get("kcal"), 5000)
    if kcal is None and (kj := numero(datos.get("kj"), 21000)) is not None:
        kcal = round(kj / _KJ_POR_KCAL, 1)
        avisos.append("La etiqueta solo indica kJ; se convirtió a kcal.")
    if kcal is not None:
        valores["kcal"] = kcal
    for campo in ("proteina_g", "grasa_g", "carbo_g"):
        if (v := numero(datos.get(campo), 1000)) is not None:
            valores[campo] = v
    for n in NUTRIENTES_EXTRA:
        v = numero(datos.get(n.campo), 100000)
        if v is None and n.campo == "sodio_mg":
            if (sodio_g := numero(datos.get("sodio_g"), 100)) is not None:
                v = g_a_mg(sodio_g)
            elif (sal := numero(datos.get("sal_g"), 100)) is not None:
                v = sal_g_a_sodio_mg(sal)
                avisos.append("La etiqueta indica sal; se convirtió a sodio (÷ 2,5).")
        if v is not None:
            valores[n.campo] = v

    cantidad = numero(datos.get("cantidad_referencia"), 5000) or None
    if not valores:
        avisos.append("No se leyó ningún valor. Prueba con una foto más nítida y de frente.")
    elif cantidad is None:
        avisos.append("No se leyó a qué cantidad corresponden los valores: indícala.")
    if None not in (p := [valores.get(c) for c in ("kcal", "proteina_g", "grasa_g", "carbo_g")]):
        esperado = 4 * p[1] + 9 * p[2] + 4 * p[3]  # type: ignore[operator]
        if abs(esperado - p[0]) > max(25.0, 0.25 * esperado):  # type: ignore[operator]
            avisos.append(
                "Las kcal no cuadran con los macros: compara los números con la foto."
            )
    if cantidad and sum(valores.get(c, 0) for c in ("proteina_g", "grasa_g", "carbo_g")) > cantidad * 1.05:
        avisos.append("Los macros suman más que la cantidad indicada: revísala.")

    def texto(clave: str) -> Optional[str]:
        v = datos.get(clave)
        return " ".join(v.split())[:120] or None if isinstance(v, str) else None

    return Etiqueta(
        nombre=texto("nombre"),
        marca=texto("marca"),
        unidad_base="ml" if datos.get("unidad") == "ml" else "g",
        cantidad_referencia=cantidad,
        valores=valores,
        avisos=avisos,
    )


def identificar_plato(url_datos: str, proveedor: Any) -> tuple[str, list[IngredienteMencionado]]:
    """(nombre del plato, ingredientes a la vista), siempre sin cantidades."""
    datos = _preguntar(proveedor, _PROMPT_PLATO, leer_imagen(url_datos), "ingredientes")
    ingredientes: list[IngredienteMencionado] = []
    lista = datos.get("ingredientes")
    for i in lista if isinstance(lista, list) else []:
        try:
            m = IngredienteMencionado.model_validate(i)
        except ValidationError:
            continue
        ingredientes.append(m.model_copy(update={"cantidad": None, "medida": None, "tamano": None}))
    if not ingredientes:
        raise FotoNoValida("No reconocí comida en la foto. Prueba con otra o descríbela por escrito.")
    plato = datos.get("plato")
    nombre = " ".join(plato.split())[:100] if isinstance(plato, str) else ""
    return nombre or "Plato de la foto", ingredientes[:MAX_INGREDIENTES]
