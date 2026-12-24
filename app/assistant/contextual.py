"""Qué ofrecer después de cada respuesta. Son reglas: no usa la IA ni la red."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from datetime import date
from typing import Any, Optional

from app.agent.operations import (
    AltaAlimentoOp,
    BuscarAlimentoOp,
    BuscarRecetaWebOp,
    ConsultarAlimentosOp,
    ConsultarTotalesOp,
    InvestigarOp,
    ListarItemsOp,
    ResponderOp,
    SugerirOp,
)
from app.assistant.capacidades import CAPACIDADES, Accion, Estado, decir, disponible, ir_a, operar
from app.models.domain import Alimento
from app.settings_store import AjustesAsistente

MAX_ACCIONES = 3
# Turnos que deben pasar para volver a ofrecer lo mismo.
TURNOS_SIN_REPETIR = 5
# Descartes tras los que una sugerencia deja de mostrarse.
MAX_DESCARTES = 3
# Operación -> clave de la sugerencia que lleva a ella.
_PEDIDAS = {"sugerir": "que_falta", "consultar_totales": "totales"}


class AsistenteContextual:
    """Elige las acciones y recuerda qué se mostró, se usó o se descartó."""

    def __init__(
        self,
        servicio: Callable[[], Any],
        *,
        activo: Callable[[], bool],
        leer: Callable[[], AjustesAsistente],
        guardar: Callable[[AjustesAsistente], None],
    ) -> None:
        self._obtener_servicio = servicio
        self._activo = activo
        self._leer = leer
        self._guardar = guardar
        self._mostradas: deque[set[str]] = deque(maxlen=TURNOS_SIN_REPETIR)

    @property
    def _servicio(self) -> Any:
        return self._obtener_servicio()

    # --- después de cada respuesta ---
    def acciones(self, resultado: Any, fecha: date) -> list[Accion]:
        """De 0 a 3 acciones. Las que son parte de la respuesta van siempre."""
        if resultado.requiere_confirmacion:
            return []  # primero, la decisión pendiente
        estado = self._servicio.estado_capacidades()
        directas = [
            a
            for a in (Accion.model_validate(d) for d in resultado.datos.pop("acciones", []))
            if disponible(a.capacidad, estado)
        ][:MAX_ACCIONES]
        contextuales: list[Accion] = []
        if self._activo():
            memoria = self._leer()
            recientes = set().union(*self._mostradas)
            for a in self._candidatas(resultado, fecha, estado, memoria):
                if len(directas) + len(contextuales) >= MAX_ACCIONES:
                    break
                if (
                    disponible(a.capacidad, estado)
                    and a.clave not in recientes
                    and memoria.descartes.get(_tipo(a.clave), 0) < MAX_DESCARTES
                ):
                    contextuales.append(a)
        mostradas = {a.clave for a in contextuales if a.clave}
        # Lo que acaba de pedir tampoco se le vuelve a ofrecer.
        pedida = _PEDIDAS.get(getattr(resultado.operacion, "tipo", ""))
        self._mostradas.append(mostradas | ({pedida} if pedida else set()))
        return directas + contextuales

    def _candidatas(
        self, r: Any, fecha: date, estado: Estado, memoria: AjustesAsistente
    ) -> Iterable[Accion]:
        op, dia = r.operacion, fecha.isoformat()
        if r.error == "busqueda":
            if not estado.web:
                yield ir_a("busqueda", "Activar la búsqueda web", "activar_web")
            if isinstance(op, BuscarAlimentoOp):
                yield ir_a("alimentos", "Escribir los valores a mano", "a_mano")
            return
        if r.error:
            return

        if isinstance(op, AltaAlimentoOp) and r.cambio:
            alimento = Alimento.model_validate(r.datos["alimento"])
            yield self._registrar(alimento, dia)
        elif isinstance(op, ConsultarAlimentosOp):
            for d in r.datos.get("alimentos", [])[:2]:
                yield self._registrar(Alimento.model_validate(d), dia)
        elif isinstance(op, BuscarAlimentoOp):
            if not r.datos.get("candidatos"):
                yield ir_a("alimentos", "Escribir los valores a mano", "a_mano")
            return
        elif isinstance(op, BuscarRecetaWebOp):
            receta = r.datos.get("receta") or {}
            faltan = [g["nombre"] for g in receta.get("ingredientes", []) if not g["alimento_id"]]
            for nombre in faltan[:2]:
                yield operar(
                    "buscar_alimento", f"Buscar datos de {nombre}"[:70],
                    f"buscar:{nombre.casefold()}", consulta=nombre[:80],
                )
            return
        elif isinstance(op, InvestigarOp):
            if r.datos.get("investigacion") and op.modo != "profundo":
                yield operar(
                    "investigar", "Investigar más a fondo", "profundizar",
                    pregunta=op.pregunta, tema=op.tema, consulta_en=op.consulta_en, modo="profundo",
                )
            return

        if r.cambio or isinstance(op, (ConsultarTotalesOp, ListarItemsOp)):
            objetivos = self._servicio.objetivos()
            if objetivos is None or objetivos.kcal_diarias is None:
                yield ir_a("objetivos", "Fijar mis objetivos", "objetivos")
            elif fecha == self._servicio.fecha_hoy():
                yield operar("sugerir", "¿Qué me falta comer?", "que_falta", fecha=dia)
        if r.cambio:
            yield operar("consultar_totales", "Ver el total del día", "totales", fecha=dia)
        elif isinstance(op, (ConsultarTotalesOp, SugerirOp)):
            yield ir_a("historial", "Ver mi historial", "historial")
        # Una función sin estrenar, como mucho.
        if r.cambio or isinstance(op, ResponderOp):
            for a in (
                ir_a("importar", "Importar una receta tuya", "importar"),
                ir_a("foto", "Estimar un plato con una foto", "foto"),
            ):
                if disponible(a.capacidad, estado) and a.capacidad not in memoria.descubiertas:
                    yield a
                    break

    @staticmethod
    def _registrar(a: Alimento, dia: str) -> Accion:
        # Con peso por unidad es más natural «1 unidad» que 100 g.
        cantidad, unidad = (1, "unidad") if a.peso_referencia_g else (100, a.unidad_base.value)
        return operar(
            "agregar_item", f"Registrar {cantidad} {unidad} de {a.nombre}", f"registrar:{a.id}",
            alimento_id=a.id, cantidad=cantidad, unidad=unidad, fecha=dia,
        )

    # --- bienvenida ---
    def bienvenida(self, fecha: date, hora: int) -> dict[str, Any]:
        """Propuesta del día y hasta 3 ejemplos que funcionan con esta configuración."""
        estado, memoria = self._servicio.estado_capacidades(), self._leer()
        proactiva: Optional[dict[str, Any]] = None
        if self._activo():
            datos = self._servicio.sugerir(fecha)
            if datos.get("proactiva"):
                acciones = [Accion.model_validate(d) for d in datos["acciones"]]
                proactiva = {
                    "mensaje": datos["mensaje"],
                    "acciones": [a for a in acciones if disponible(a.capacidad, estado)][:MAX_ACCIONES],
                }
        if not memoria.ejemplos:
            return {"proactiva": proactiva, "ejemplos": []}
        candidatas = [a for a in self._ejemplos(fecha, hora) if disponible(a.capacidad, estado)]
        if proactiva:
            candidatas = [a for a in candidatas if a.capacidad != "sugerir"]
        # El primero enseña a registrar; después, lo que aún no se ha usado.
        candidatas[1:] = sorted(candidatas[1:], key=lambda a: a.capacidad in memoria.descubiertas)
        return {"proactiva": proactiva, "ejemplos": candidatas[:MAX_ACCIONES]}

    def _ejemplos(self, fecha: date, hora: int) -> list[Accion]:
        comida = (
            "Desayuné pan con palta y un huevo frito" if hora < 11
            else "Almorcé arroz con pollo y ensalada" if hora < 16
            else "Cené una ensalada con 100 g de atún"
        )
        dia = fecha.isoformat()
        objetivos = self._servicio.objetivos()
        salida = [decir(comida)]
        if objetivos is None or objetivos.kcal_diarias is None:
            salida.append(ir_a("objetivos", "Fijar mis objetivos del día"))
        else:
            salida.append(operar("sugerir", "¿Qué me falta comer hoy?", fecha=dia))
        salida += [
            ir_a("importar", "Importar una receta que ya tengo"),
            ir_a("foto", "Leer una etiqueta con una foto"),
            operar(
                "investigar", "¿La quinua tiene gluten?", pregunta="¿La quinua tiene gluten?",
                tema="alimento", consulta_en="quinoa gluten celiac disease",
            ),
            operar("buscar_receta_web", "Buscar una receta de ceviche", consulta="ceviche"),
            operar("consultar_totales", "Ver el total de hoy", fecha=dia),
        ]
        if recetas := self._servicio.recetas():
            receta = recetas[-1]
            salida.append(operar(
                "agregar_receta", f"Registrar 1 porción de {receta.nombre}",
                receta_id=receta.id, cantidad=1, unidad="porcion", fecha=dia,
            ))
        return salida

    # --- memoria ---
    def usar(self, capacidad: str, clave: Optional[str] = None) -> None:
        """Se usó una función: deja de anunciarse, y sus descartes se olvidan."""
        m = self._leer()
        if capacidad not in CAPACIDADES:
            return
        if capacidad in m.descubiertas and not m.descartes.get(_tipo(clave)):
            return
        self._guardar(m.model_copy(update={
            "descubiertas": sorted({*m.descubiertas, capacidad}),
            "descartes": {k: v for k, v in m.descartes.items() if k != _tipo(clave)},
        }))

    def descartar(self, claves: Iterable[str]) -> None:
        m = self._leer()
        descartes = dict(m.descartes)
        for tipo in {_tipo(c) for c in claves if c}:
            descartes[tipo] = min(MAX_DESCARTES, descartes.get(tipo, 0) + 1)
        self._guardar(m.model_copy(update={"descartes": descartes}))


def _tipo(clave: Optional[str]) -> str:
    """«registrar:arroz» -> «registrar»: se descarta el tipo, y no se guarda la comida."""
    return (clave or "").partition(":")[0]
