"""Del texto o la foto de una receta a un borrador que el usuario revisa.

Los cuatro caminos (texto, enlace, foto y archivo) acaban aquí. La IA solo
separa la receta en partes: cada cantidad debe estar escrita en el original y
los valores nutricionales los resuelve el motor de estimación. No guarda nada.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from app.core.texto import normalizar
from app.estimation.fotos import leer_imagen
from app.estimation.motor import (
    Buscar,
    Estimacion,
    Ingrediente,
    IngredienteMencionado,
    calcular,
    cantidad_mencionada,
    estimar,
)
from app.estimation.porciones import singular_medida
from app.models.domain import Alimento
from app.prompts import cargar_prompt
from app.providers.base import ProveedorError, admite_imagenes
from app.recetas_import.enlace import leer_enlace
from app.recetas_import.extraer import MAX_TEXTO, DocumentoNoValido, leer_archivo, limpiar
from app.research.lectura import delimitar
from app.search.base import json_de_respuesta, numero

Origen = Literal["texto", "enlace", "foto", "archivo"]
MAX_INGREDIENTES_RECETA = 40
_MAX_BUSQUEDAS = 6
MAX_PASOS = 40

_PROMPT = cargar_prompt("importar_receta")
_DESCRIPCION = {
    "texto": "este texto",
    "enlace": "esta página web",
    "foto": "la foto adjunta",
    "archivo": "este documento",
}
_PASOS_PROPIOS = "la preparación tal como está escrita, un elemento por paso; [] si no aparece."
# De una web ajena se guarda un resumen y el enlace, no su texto.
_PASOS_WEB = "un resumen breve de la preparación con tus palabras, de 8 pasos como máximo."
# Medidas exactas que el motor no conoce -> (medida del motor, factor).
_EQUIVALENTES = {
    "l": ("ml", 1000.0), "litro": ("ml", 1000.0), "lt": ("ml", 1000.0),
    "lb": ("g", 453.592), "libra": ("g", 453.592),
    "oz": ("g", 28.3495), "onza": ("g", 28.3495),
    "gramo": ("g", 1.0), "gr": ("g", 1.0), "kilo": ("kg", 1.0), "kilogramo": ("kg", 1.0),
}


class Borrador(BaseModel):
    nombre: str
    porciones: Optional[float] = None
    pasos: list[str] = Field(default_factory=list)
    url: Optional[str] = None
    estimacion: Estimacion
    avisos: list[str] = Field(default_factory=list)


def importar(
    origen: str,
    contenido: str,
    *,
    proveedor: Any,
    alimentos: Sequence[Alimento],
    buscar: Optional[Buscar] = None,
) -> Borrador:
    """Lee la receta y la resuelve. Lanza DocumentoNoValido o ProveedorError."""
    if origen not in _DESCRIPCION:
        raise DocumentoNoValido("Elige texto, enlace, foto o archivo.")
    if proveedor is None:
        raise ProveedorError("Para importar recetas hace falta una IA. Actívala en Configuración.")
    url: Optional[str] = None
    texto: Optional[str] = None
    imagenes: list[Any] = []
    if origen == "foto":
        if not admite_imagenes(proveedor):
            raise ProveedorError("El modelo activo no lee fotos. Elige uno con visión en Configuración.")
        imagenes = [leer_imagen(contenido)]
    elif origen == "enlace":
        texto, url = leer_enlace(contenido)
    elif origen == "archivo":
        texto = leer_archivo(contenido)
    else:
        texto = limpiar(contenido if isinstance(contenido, str) else "")
        if len(texto) < 20:
            raise DocumentoNoValido("Pega la receta con sus ingredientes.")

    avisos: list[str] = []
    if texto is not None and len(texto) > MAX_TEXTO:
        texto = texto[:MAX_TEXTO]
        avisos.append("El texto es muy largo: solo se leyó el principio.")
    datos = _preguntar(proveedor, origen, texto, imagenes)
    return interpretar(datos, origen=origen, texto=texto, url=url, alimentos=alimentos, buscar=buscar, avisos=avisos)


def _preguntar(proveedor: Any, origen: str, texto: Optional[str], imagenes: list[Any]) -> dict[str, Any]:
    prompt = _PROMPT.format(
        origen=_DESCRIPCION[origen],
        pasos=_PASOS_WEB if origen == "enlace" else _PASOS_PROPIOS,
        documento=f"\n{delimitar(1, 'receta', texto)}" if texto else "",
    )
    opciones: dict[str, Any] = {
        "format_json": True,
        # Una receta larga no cabe en la respuesta corta habitual.
        "options": {"temperature": 0, "num_predict": 6000},
        "timeout": 120,
    }
    if imagenes:
        opciones["imagenes"] = imagenes
    datos = json_de_respuesta(proveedor.generate(prompt, **opciones), "ingredientes")
    if datos is None:
        raise ProveedorError("El modelo no devolvió una receta legible. Prueba de nuevo o con otro modelo.")
    return datos


def interpretar(
    datos: dict[str, Any],
    *,
    origen: str,
    texto: Optional[str],
    url: Optional[str] = None,
    alimentos: Sequence[Alimento] = (),
    buscar: Optional[Buscar] = None,
    avisos: Optional[list[str]] = None,
) -> Borrador:
    """Comprueba lo que dijo la IA contra el original y calcula."""
    avisos = list(avisos or [])
    mencionados: list[IngredienteMencionado] = []
    lineas: list[str] = []
    descartadas = 0
    original = normalizar(texto) if texto is not None else None
    crudos = datos.get("ingredientes")
    for i in crudos if isinstance(crudos, list) else []:
        leido = _ingrediente(i)
        if leido is None:
            continue
        m, linea = leido
        # Con texto delante, la línea y su número tienen que estar en él.
        if m.cantidad is not None and original is not None:
            esta = bool(linea) and normalizar(linea) in original
            if not cantidad_mencionada(m.cantidad, linea if esta else texto or ""):
                m = m.model_copy(update={"cantidad": None, "medida": None})
                descartadas += 1
        mencionados.append(_unidades(m))
        lineas.append(linea)
        if len(mencionados) >= MAX_INGREDIENTES_RECETA:
            avisos.append(f"Solo se importan {MAX_INGREDIENTES_RECETA} ingredientes.")
            break
    if not mencionados:
        raise DocumentoNoValido("No encontré una receta con ingredientes. Revisa el contenido o prueba con otro.")
    if descartadas:
        avisos.append(
            f"{descartadas} {'cantidad no estaba' if descartadas == 1 else 'cantidades no estaban'} "
            "en el original y se dejaron en blanco."
        )

    porciones = numero(datos.get("porciones"), 1000)
    if porciones is not None and (
        porciones <= 0 or (texto is not None and not cantidad_mencionada(porciones, texto))
    ):
        porciones = None
    if porciones is None:
        avisos.append("No indica para cuántas porciones es: escríbelo antes de guardar.")
    if origen == "foto":
        avisos.append("Leída de una foto: compara las cantidades con la imagen.")
    otras = [t for t in (_texto(o, 80) for o in _lista(datos.get("otras"))) if t][:5]
    # En una web, las demás suelen ser enlaces a otras páginas.
    if otras and origen != "enlace":
        avisos.append(f"Hay más recetas ({', '.join(otras)}): impórtalas por separado, pegando su texto.")

    nombre = _texto(datos.get("nombre"), 100) or "Receta importada"
    estimacion = estimar(
        nombre,
        mencionados,
        alimentos,
        buscar=buscar,
        suponer=False,
        maximo=MAX_INGREDIENTES_RECETA,
        busquedas=_MAX_BUSQUEDAS,
    )
    for ingrediente, linea in zip(estimacion.ingredientes, lineas):
        ingrediente.texto = linea or None
    pasos = [t for t in (_texto(p, 1000) for p in _lista(datos.get("pasos"))) if t]
    return Borrador(
        nombre=nombre,
        porciones=porciones,
        pasos=pasos[:MAX_PASOS],
        url=url,
        estimacion=estimacion,
        avisos=avisos,
    )


def _lista(valor: Any) -> list[Any]:
    return valor if isinstance(valor, list) else []


def _texto(valor: Any, limite: int) -> str:
    return " ".join(valor.split())[:limite] if isinstance(valor, str) else ""


def _ingrediente(i: Any) -> Optional[tuple[IngredienteMencionado, str]]:
    if not isinstance(i, dict):
        return None
    limpio = {**i, "nombre": _texto(i.get("nombre"), 80), "en": _texto(i.get("en"), 80) or None}
    limpio["cantidad"] = numero(i.get("cantidad"), 10000) or None
    limpio["medida"] = normalizar(_texto(i.get("medida"), 20)) or None
    for campo, validos in (("tamano", ("pequeno", "mediano", "grande")), ("estado", ("crudo", "cocido"))):
        if limpio.get(campo) not in validos:
            limpio[campo] = None
    # Una receta parte de ingredientes sin cocinar, salvo que diga otra cosa.
    limpio["estado"] = limpio["estado"] or "crudo"
    try:
        return IngredienteMencionado.model_validate(limpio), _texto(i.get("texto"), 200).lstrip("-•*· ")
    except ValidationError:
        return None


def _unidades(m: IngredienteMencionado) -> IngredienteMencionado:
    if m.cantidad is None:
        return m.model_copy(update={"medida": None})
    escrita = singular_medida(m.medida or "")
    medida, factor = _EQUIVALENTES.get(escrita, (escrita or None, 1.0))
    cantidad = m.cantidad * factor
    return m.model_copy(update={"cantidad": cantidad, "medida": medida}) if cantidad <= 10000 else m


def cambiar_ingrediente(
    plato: str,
    ingredientes: Sequence[Ingrediente],
    indice: int,
    nombre: str,
    alimentos: Sequence[Alimento],
    buscar: Optional[Buscar] = None,
) -> Estimacion:
    """Empareja un ingrediente con otro alimento, con la misma cantidad escrita."""
    nombre = _texto(nombre, 80)
    if not nombre or not 0 <= indice < len(ingredientes):
        raise ValueError("Escribe el nombre del alimento.")
    lista = list(ingredientes)
    anterior = lista[indice]
    mencion = (anterior.mencion or IngredienteMencionado(nombre=nombre, estado="crudo")).model_copy(
        update={"nombre": nombre, "en": None}
    )
    if anterior.exacta and anterior.cantidad:  # gramos que ya puso el usuario
        mencion = mencion.model_copy(update={"cantidad": anterior.cantidad, "medida": anterior.unidad})
    nuevo = estimar(plato, [mencion], alimentos, buscar=buscar, suponer=False).ingredientes[0]
    nuevo.texto = anterior.texto
    lista[indice] = nuevo
    return calcular(plato, lista, alimentos)

