"""Estimación de una comida a partir de sus ingredientes.

La IA solo dice qué ingredientes hay, cómo están cocinados y qué cantidades
mencionó el usuario. Aquí se decide de dónde salen los valores y los gramos, y
se calcula todo. Orden de los valores nutricionales:

1. alimentos guardados por el usuario (incluye etiquetas y códigos de barras),
2. alimentos comunes de USDA (porciones.json),
3. búsqueda en USDA y Open Food Facts,
4. nada: el ingrediente queda sin datos y se avisa; nunca se inventa.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from app.core.cobertura import cobertura_items, exactos
from app.core.condimentos import es_condimento
from app.core.errors import NutritionError
from app.core.nutrition import calcular_desde_alimento, sin_calcular
from app.core.results import ItemCalculado, Nutrientes
from app.core.texto import normalizar, raices
from app.core.units import convertir_a_gramos
from app.estimation.porciones import (
    AlimentoComun,
    Cantidad,
    buscar_comun,
    cantidad_en_ml,
    cantidad_exacta,
    describir_medida,
    opciones_porcion,
    por_fdc,
    resolver_cantidad,
)
from app.models.domain import Alimento, Unidad
from app.models.nutrientes import CAMPOS_EXTRA
from app.search.base import BusquedaError, CandidatoAlimento
from app.search.web import aparece

Buscar = Callable[..., Any]
Confianza = Literal["alta", "media", "baja"]

MAX_INGREDIENTES = 15
_MAX_BUSQUEDAS = 4
_BASICOS = ("kcal", "proteina_g", "grasa_g", "carbo_g")
_CAMPOS = (*_BASICOS, *CAMPOS_EXTRA)

# Reglas de confianza: amplitud del rango de kcal respecto al valor central.
_AMPLITUD_ALTA = 0.15
_AMPLITUD_MEDIA = 0.40
_REPARTO = 0.40
# Por debajo de esto, precisar un ingrediente ya no cambia el resultado.
_PREGUNTA_MINIMA = 0.05


class IngredienteMencionado(BaseModel):
    """Lo que la IA entiende de un ingrediente. Sin valores nutricionales."""

    model_config = {"extra": "ignore"}

    nombre: str = Field(min_length=1, max_length=80)
    en: Optional[str] = Field(default=None, max_length=80)
    estado: Optional[Literal["crudo", "cocido"]] = None
    cantidad: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    medida: Optional[str] = Field(default=None, max_length=20)
    tamano: Optional[Literal["pequeno", "mediano", "grande"]] = None


class Ingrediente(BaseModel):
    """Un ingrediente resuelto. Va y vuelve de la interfaz para recalcular.

    ``clave`` dice de dónde salen los valores: ``tuyo:<id>``, ``usda:<fdc>`` o
    ``web`` (los valores viajan en ``valores``). Vacía significa sin datos.
    """

    model_config = {"extra": "ignore"}

    nombre: str = Field(min_length=1, max_length=120)
    clave: str = Field(default="", max_length=160)
    alimento: Optional[str] = Field(default=None, max_length=200)
    fuente: Optional[str] = Field(default=None, max_length=200)
    unidad: Literal["g", "ml"] = "g"
    cantidad: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    minimo: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    maximo: Optional[float] = Field(default=None, gt=0.0, le=10000.0)
    medida: Optional[str] = Field(default=None, max_length=60)
    exacta: bool = False
    supuesta: bool = False
    aviso: Optional[str] = Field(default=None, max_length=300)
    valores: dict[str, float] = Field(default_factory=dict)
    # Recetas importadas: la línea original y lo que se entendió de ella, para
    # poder cambiar de alimento sin perder la cantidad escrita.
    texto: Optional[str] = Field(default=None, max_length=200)
    mencion: Optional[IngredienteMencionado] = None
    # Solo para mostrar: los recalcula el motor.
    kcal: Optional[float] = None


class Pregunta(BaseModel):
    indice: int
    texto: str
    opciones: list[dict[str, Any]] = Field(default_factory=list)


class Estimacion(BaseModel):
    plato: str
    ingredientes: list[Ingrediente]
    total: dict[str, Optional[float]]
    # Suma de lo conocido cuando falta algún dato: «al menos X».
    al_menos: dict[str, float] = Field(default_factory=dict)
    rango: dict[str, tuple[float, float]] = Field(default_factory=dict)
    confianza: Confianza
    motivos: list[str] = Field(default_factory=list)
    supuestos: list[str] = Field(default_factory=list)
    pregunta: Optional[Pregunta] = None


@dataclass
class _Datos:
    """De dónde salen los valores de un ingrediente."""

    clave: str
    alimento: Alimento
    comun: Optional[AlimentoComun] = None


# ---------------------------------------------------------------------------
# Cantidades que dijo el usuario
# ---------------------------------------------------------------------------
_EN_LETRAS = {
    0.25: "cuarto|cuarta", 0.33: "tercio", 0.5: "medio|media|mitad", 0.75: "tres cuartos",
    1: "un|una|uno", 2: "dos|par", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis",
    7: "siete", 8: "ocho", 9: "nueve", 10: "diez", 12: "doce|docena", 15: "quince", 20: "veinte",
}
_SIMBOLOS = {"½": ".5", "¼": ".25", "¾": ".75", "⅓": ".33", "⅔": ".67"}


def cantidad_mencionada(valor: float, texto: str) -> bool:
    """True si el usuario escribió esa cantidad, con cifras o con letras."""
    crudo = texto
    for simbolo, decimal in _SIMBOLOS.items():
        crudo = re.sub(rf"(\d)\s*{simbolo}", rf"\g<1>{decimal}", crudo).replace(simbolo, "0" + decimal)
    # «1 1/2» es uno y medio, no dos números.
    crudo = re.sub(
        r"\b(\d+)\s+(\d)\s*/\s*([2-9])\b",
        lambda m: f"{int(m[1]) + int(m[2]) / int(m[3]):.2f}",
        crudo,
    )
    crudo = re.sub(
        r"\b(\d)\s*/\s*([2-9])\b", lambda m: f"{int(m[1]) / int(m[2]):.2f}", crudo
    )
    if aparece(valor, crudo) or aparece(round(valor, 2), crudo):
        return True
    plano = normalizar(texto)
    letras = _EN_LETRAS.get(round(valor, 2))
    if letras and re.search(rf"\b(?:{letras})\b", plano):
        return True
    entero = int(valor)
    if entero and round(valor - entero, 2) == 0.5:  # «dos y media», «taza y media»
        return "y medi" in plano
    return False


def solo_mencionadas(
    ingredientes: Sequence[IngredienteMencionado], texto: str
) -> list[IngredienteMencionado]:
    """Quita las cantidades que la IA puso y el usuario no dijo."""
    return [
        i if i.cantidad is None or cantidad_mencionada(i.cantidad, texto)
        else i.model_copy(update={"cantidad": None, "medida": None})
        for i in ingredientes
    ]


# ---------------------------------------------------------------------------
# De dónde salen los valores
# ---------------------------------------------------------------------------
_ESTADOS = raices("cocido") | raices("cocida") | raices("crudo") | raices("cruda")


def _alimento_comun(c: AlimentoComun) -> Alimento:
    return Alimento(
        id=f"usda_{c.fdc_id}",
        nombre=c.nombre,
        fuente=c.fuente,
        notas=f"Valores de {c.fuente} ({c.base}).",
        **{f"{campo}_por_100": v for campo, v in c.por_100.items()},
    )


def _del_usuario(
    m: IngredienteMencionado, comun: Optional[AlimentoComun], alimentos: Sequence[Alimento]
) -> Optional[Alimento]:
    """Un alimento guardado que sea ese ingrediente, no solo parecido.

    Debe llamarse igual o corresponder al mismo alimento común. Si sus kcal
    no son creíbles frente a ese común (arroz crudo frente a cocido), se
    descarta: usarlo duplicaría o partiría el resultado.
    """
    pedido = raices(m.nombre) - _ESTADOS
    for a in alimentos:
        if a.kcal_por_100 is None:
            continue
        palabras = raices(a.nombre)
        crudo = bool(palabras & (raices("crudo") | raices("cruda")))
        cocido = bool(palabras & (raices("cocido") | raices("cocida")))
        if (crudo and m.estado == "cocido") or (cocido and m.estado == "crudo"):
            continue
        igual = palabras - _ESTADOS == pedido
        if not igual and not (comun and buscar_comun(a.nombre, m.estado) is comun):
            continue
        if comun and not _kcal_parecidas(a.kcal_por_100, comun.por_100["kcal"]):
            continue
        return a
    return None


def _kcal_parecidas(a: float, b: float) -> bool:
    return abs(a - b) <= max(25.0, 0.5 * max(a, b))


def _buscar_fuera(m: IngredienteMencionado, buscar: Buscar) -> Optional[CandidatoAlimento]:
    """El primer resultado con kcal cuyo nombre contenga lo que se buscó."""
    try:
        encontrados = buscar(m.nombre, consulta_en=m.en).candidatos
    except BusquedaError:
        return None
    ingles, espanol = raices(m.en or ""), raices(m.nombre) - _ESTADOS
    for c in encontrados:
        if c.kcal_por_100 is None or c.confianza != "verificado":
            continue
        palabras = raices(f"{c.nombre} {c.marca or ''}")
        if (ingles and ingles - raices("cooked raw") <= palabras) or (espanol and espanol <= palabras):
            return c
    return None


def _alimento_de_candidato(c: CandidatoAlimento) -> Alimento:
    return Alimento(
        id="web",
        nombre=(c.nombre_es or c.nombre)[:120],
        marca=c.marca[:120] if c.marca else None,
        unidad_base=Unidad(c.unidad_base),
        kcal_por_100=c.kcal_por_100,
        proteina_g_por_100=c.proteina_g_por_100,
        grasa_g_por_100=c.grasa_g_por_100,
        carbo_g_por_100=c.carbo_g_por_100,
        **c.extras_conocidos(),
        fuente=c.fuente,
        notas=c.notas()[:1000],
    )


def _valores(a: Alimento) -> dict[str, float]:
    return {
        c: v for c in _CAMPOS if (v := getattr(a, f"{c}_por_100")) is not None
    }


# ---------------------------------------------------------------------------
# Estimar
# ---------------------------------------------------------------------------
def estimar(
    plato: str,
    mencionados: Sequence[IngredienteMencionado],
    alimentos: Sequence[Alimento],
    *,
    buscar: Optional[Buscar] = None,
    total_g: Optional[float] = None,
    suponer: bool = True,
    maximo: int = MAX_INGREDIENTES,
    busquedas: int = _MAX_BUSQUEDAS,
) -> Estimacion:
    """Resuelve cada ingrediente y calcula el conjunto. No guarda nada.

    Con ``suponer=False`` (recetas) lo que no tiene cantidad se deja pendiente:
    una porción corriente no dice cuánto lleva una olla entera.
    """
    mencionados = list(mencionados)[:maximo]
    datos: list[Optional[_Datos]] = []
    for m in mencionados:
        comun = buscar_comun(m.nombre, m.estado)
        if comun is None and m.estado == "crudo" and not suponer:
            comun = buscar_comun(m.nombre, "cocido")
        propio = _del_usuario(m, comun, alimentos)
        if propio is not None:
            datos.append(_Datos(f"tuyo:{propio.id}", propio, comun))
        elif comun is not None:
            datos.append(_Datos(f"usda:{comun.fdc_id}", _alimento_comun(comun), comun))
        else:
            datos.append(None)

    pendientes = [i for i, d in enumerate(datos) if d is None][:busquedas] if buscar else []
    if pendientes:
        with ThreadPoolExecutor(max_workers=len(pendientes)) as pool:
            hallados = pool.map(lambda i: _buscar_fuera(mencionados[i], buscar), pendientes)
            for i, c in zip(pendientes, hallados):
                if c is not None:
                    datos[i] = _Datos("web", _alimento_de_candidato(c))

    ingredientes = [_ingrediente(m, d) for m, d in zip(mencionados, datos)]
    if not suponer:
        ingredientes = [_sin_suponer(i, m) for i, m in zip(ingredientes, mencionados)]
    supuestos: list[str] = []
    con_datos = [i for i in ingredientes if i.clave and i.cantidad]
    suma = sum(i.cantidad for i in con_datos)  # type: ignore[misc]
    # Si falta algún ingrediente, el resto del peso es suyo: solo se reduce lo
    # que no cabría en el plato, nunca se estira lo conocido para llenarlo.
    if total_g and suma and (len(con_datos) == len(ingredientes) or suma > total_g):
        factor = total_g / suma
        for i in con_datos:
            # Con el peso total fijo, lo que sube uno baja otro: margen menor.
            i.cantidad *= factor  # type: ignore[operator]
            i.minimo, i.maximo = (i.cantidad * (1 - _REPARTO), i.cantidad * (1 + _REPARTO))
            i.medida, i.exacta, i.supuesta = None, False, False
        supuestos.append(f"Repartí los {total_g:g} g entre los ingredientes en su proporción habitual.")
    return calcular(plato, ingredientes, alimentos, supuestos=supuestos)


def _ingrediente(m: IngredienteMencionado, d: Optional[_Datos]) -> Ingrediente:
    nombre = m.nombre[:1].upper() + m.nombre[1:]
    if d is None:
        return Ingrediente(
            nombre=nombre,
            cantidad=m.cantidad if m.medida == "g" else None,
            aviso="Sin datos nutricionales: no se cuenta en el total.",
        )
    unidad = d.alimento.unidad_base.value
    cantidad, aviso = _cantidad(m, d)
    if d.comun and m.estado == "cocido" and d.comun.estado == "crudo" and d.clave.startswith("usda:"):
        aviso = "Valores en crudo: no tengo los de este ingrediente cocido."
    if d.clave == "web":
        aviso = "Encontrado por búsqueda: comprueba que sea este alimento."
    return Ingrediente(
        nombre=nombre,
        clave=d.clave,
        alimento=d.alimento.nombre,
        fuente="Tu alimento" if d.clave.startswith("tuyo:") else d.alimento.fuente,
        unidad=unidad,
        cantidad=cantidad.central if cantidad else None,
        minimo=cantidad.minimo if cantidad else None,
        maximo=cantidad.maximo if cantidad else None,
        medida=cantidad.texto if cantidad and not cantidad.exacta else None,
        exacta=bool(cantidad and cantidad.exacta),
        supuesta=bool(cantidad and cantidad.supuesta),
        aviso=aviso,
        valores=_valores(d.alimento) if d.clave == "web" else {},
    )


def _sin_suponer(i: Ingrediente, m: IngredienteMencionado) -> Ingrediente:
    cambios: dict[str, Any] = {"mencion": m}
    comun = _comun_de(i) if i.clave.startswith("usda:") else None
    if m.estado == "crudo" and comun and comun.estado == "cocido":
        cambios["aviso"] = "Valores ya cocido: no tengo los de este ingrediente crudo."
    if i.clave and (i.supuesta or i.cantidad is None):
        escrita = f"{describir_medida(m.cantidad, m.medida or 'unidad')}" if m.cantidad else ""
        cambios.update(
            cantidad=None, minimo=None, maximo=None, medida=None, supuesta=False, exacta=False,
            aviso=f"No sé cuánto pesa «{escrita}»: indícalo." if escrita
            else "Sin cantidad: indícala si la sabes.",
        )
    return i.model_copy(update=cambios)


def _cantidad(m: IngredienteMencionado, d: _Datos) -> tuple[Optional[Cantidad], Optional[str]]:
    a = d.alimento
    if a.unidad_base == Unidad.ML:
        c = cantidad_en_ml(m.cantidad, m.medida)
        if c is None and d.comun:
            # La porción corriente en medidas de volumen, sin pasar por gramos.
            n_min, n_med, n_max = d.comun.porcion
            medidas = [cantidad_en_ml(n, d.comun.porcion_medida) for n in (n_min, n_med, n_max)]
            if all(medidas):
                bajo, medio, alto = medidas
                c = Cantidad(
                    medio.central, bajo.central, alto.central, medio.texto, supuesta=True  # type: ignore[union-attr]
                )
        return c, None if c else "Indica cuántos ml había."
    if m.cantidad and m.medida in ("g", "kg"):
        return cantidad_exacta(m.cantidad * (1000 if m.medida == "kg" else 1)), None
    if m.cantidad and m.medida in ("unidad", None) and a.peso_referencia_g and not m.tamano:
        # Peso por unidad que indicó el usuario.
        g = convertir_a_gramos(m.cantidad, Unidad.UNIDAD, a)
        return Cantidad(g, g, g, describir_medida(m.cantidad, "unidad"), exacta=False), None
    if d.comun:
        return resolver_cantidad(d.comun, m.cantidad, m.medida, m.tamano), None
    return None, "Indica cuántos gramos había."


# ---------------------------------------------------------------------------
# Calcular (sin IA ni red): también al editar la tarjeta
# ---------------------------------------------------------------------------
def alimento_de(i: Ingrediente, alimentos: Sequence[Alimento]) -> Optional[Alimento]:
    """El alimento que respalda un ingrediente, leído otra vez de su origen."""
    tipo, _, ref = i.clave.partition(":")
    if tipo == "tuyo":
        return next((a for a in alimentos if a.id == ref), None)
    if tipo == "usda" and ref.isdigit():
        comun = por_fdc(int(ref))
        return _alimento_comun(comun) if comun else None
    if tipo == "web":
        try:
            return Alimento(
                id="web",
                nombre=(i.alimento or i.nombre)[:120],
                unidad_base=Unidad(i.unidad),
                fuente=i.fuente,
                notas=f"Valores de {i.fuente}." if i.fuente else None,
                **{f"{c}_por_100": v for c, v in i.valores.items() if c in _CAMPOS},
            )
        except ValidationError as exc:
            raise NutritionError(f"Los valores de «{i.nombre}» no son válidos.") from exc
    return None


def _calcular(i: Ingrediente, a: Alimento, cantidad: float) -> ItemCalculado:
    return calcular_desde_alimento(cantidad, Unidad(i.unidad), a)


def calcular(
    plato: str,
    ingredientes: Sequence[Ingrediente],
    alimentos: Sequence[Alimento],
    *,
    supuestos: Sequence[str] = (),
) -> Estimacion:
    """Totales, rango, confianza y la pregunta más útil."""
    lista = [i.model_copy() for i in ingredientes]
    calculados: list[ItemCalculado] = []
    bajos: list[Nutrientes] = []
    altos: list[Nutrientes] = []
    anchos: list[float] = []
    for i in lista:
        a = alimento_de(i, alimentos)
        i.kcal = None
        anchos.append(0.0)
        if a is None or i.cantidad is None:
            # Cuenta como desconocido: el total será «al menos».
            calculados.append(sin_calcular(al_gusto=es_condimento(i.nombre)))
            continue
        i.unidad = a.unidad_base.value  # type: ignore[assignment]
        i.minimo = min(i.minimo or i.cantidad, i.cantidad)
        i.maximo = max(i.maximo or i.cantidad, i.cantidad)
        central, bajo, alto = (_calcular(i, a, c) for c in (i.cantidad, i.minimo, i.maximo))
        i.kcal = central.nutrientes.kcal
        calculados.append(central)
        bajos.append(bajo.nutrientes)
        altos.append(alto.nutrientes)
        anchos[-1] = (alto.nutrientes.kcal or 0) - (bajo.nutrientes.kcal or 0)

    total: dict[str, Optional[float]] = {}
    al_menos: dict[str, float] = {}
    cobertura = cobertura_items(calculados)
    total.update({c: exactos(cobertura).get(c) for c in CAMPOS_EXTRA})
    al_menos.update({
        c: k.minimo for c, k in cobertura.items() if k.minimo is not None and not k.completo
    })
    for campo in _BASICOS:
        valores = [getattr(c.nutrientes, campo) for c in calculados]
        conocidos = [v for v in valores if v is not None]
        total[campo] = float(sum(conocidos)) if valores and len(conocidos) == len(valores) else None
        if conocidos and total[campo] is None:
            al_menos[campo] = float(sum(conocidos))
    rango = {
        c: (
            float(sum(getattr(n, c) or 0 for n in bajos)),
            float(sum(getattr(n, c) or 0 for n in altos)),
        )
        for c in _CAMPOS
        if total[c] is not None or c in al_menos
    }

    confianza, motivos = _confianza(lista, total, al_menos, rango)
    return Estimacion(
        plato=plato,
        ingredientes=lista,
        total=total,
        al_menos=al_menos,
        rango=rango,
        confianza=confianza,
        motivos=motivos,
        supuestos=[*supuestos, *_supuestos(lista)],
        pregunta=_pregunta(lista, anchos, total.get("kcal") or al_menos.get("kcal") or 0.0),
    )


def _supuestos(lista: Sequence[Ingrediente]) -> list[str]:
    return [
        f"{i.nombre}: supuse {i.medida} ({i.cantidad:.0f} {i.unidad})."
        for i in lista
        if i.supuesta and i.cantidad is not None and i.medida
    ]


def _confianza(
    lista: Sequence[Ingrediente],
    total: dict[str, Optional[float]],
    al_menos: dict[str, float],
    rango: dict[str, tuple[float, float]],
) -> tuple[Confianza, list[str]]:
    """Por reglas; se explica con motivos, nunca con un porcentaje."""
    motivos: list[str] = []
    sin_datos = [i.nombre for i in lista if not i.clave]
    sin_cantidad = [i.nombre for i in lista if i.clave and i.cantidad is None]
    if sin_datos:
        motivos.append(f"Sin datos de {', '.join(sin_datos)}.")
    if sin_cantidad:
        motivos.append(f"Falta la cantidad de {', '.join(sin_cantidad)}.")
    if any(i.clave == "web" for i in lista):
        motivos.append("Hay ingredientes encontrados por búsqueda, sin comprobar.")
    grave = bool(motivos)

    central = total.get("kcal") or al_menos.get("kcal") or 0.0
    bajo, alto = rango.get("kcal", (0.0, 0.0))
    amplitud = round((alto - bajo) / (2 * central), 3) if central else (1.0 if alto > bajo else 0.0)
    supuestas = [i.nombre for i in lista if i.supuesta]
    if supuestas:
        motivos.append(f"Cantidad supuesta de {', '.join(supuestas)}.")
    elif amplitud > _AMPLITUD_ALTA:
        motivos.append("Las medidas a ojo dejan un margen amplio.")
    if grave or not lista or amplitud > _AMPLITUD_MEDIA:
        return "baja", motivos
    if supuestas or amplitud > _AMPLITUD_ALTA:
        return "media", motivos
    return "alta", motivos


def _pregunta(lista: Sequence[Ingrediente], anchos: Sequence[float], kcal: float) -> Optional[Pregunta]:
    """Una sola: la cantidad que falta o la que más ensancha el rango."""
    faltan = [n for n, i in enumerate(lista) if i.clave and i.cantidad is None]
    if faltan:
        n = faltan[0]
        return Pregunta(indice=n, texto=f"¿Cuánto había de {_minuscula(lista[n].nombre)}?")
    candidatos = [n for n, i in enumerate(lista) if anchos[n] > 0 and not i.exacta]
    if not candidatos:
        return None
    # Primero lo supuesto: lo que el usuario ya dijo no se le vuelve a preguntar.
    supuestos = [n for n in candidatos if lista[n].supuesta]
    if not supuestos:
        return None
    n = max(supuestos, key=lambda k: anchos[k])
    if anchos[n] < _PREGUNTA_MINIMA * max(kcal, 1.0):
        return None
    comun = _comun_de(lista[n])
    return Pregunta(
        indice=n,
        texto=f"¿Cuánto había de {_minuscula(lista[n].nombre)}?",
        opciones=opciones_porcion(comun) if comun and lista[n].unidad == "g" else [],
    )


def _comun_de(i: Ingrediente) -> Optional[AlimentoComun]:
    tipo, _, ref = i.clave.partition(":")
    if tipo == "usda" and ref.isdigit():
        return por_fdc(int(ref))
    return buscar_comun(i.nombre)


def _minuscula(nombre: str) -> str:
    return nombre[:1].lower() + nombre[1:]
