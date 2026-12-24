"""Servicio de agente sin interfaz.

Es la API que consumen tanto la CLI como la futura app de escritorio.
No imprime nada: devuelve datos y deja que la UI decida cómo mostrarlos.

Flujo:
    mensaje -> interpretar -> Operacion validada -> ejecutar -> Resultado

Las operaciones destructivas o que crean datos (alta de alimento, edición,
borrado y sobrescritura de actividad) devuelven ``requiere_confirmacion``
para que la UI muestre un diálogo antes de persistir.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from app.agent.interpreter import interpretar
from app.agent.operations import (
    AgregarItemOp,
    AgregarRecetaOp,
    AltaAlimentoOp,
    BuscarAlimentoOp,
    BuscarRecetaWebOp,
    ConsultarAlimentosOp,
    ConsultarTotalesOp,
    EditarItemOp,
    EliminarItemOp,
    EstimarComidaOp,
    InvestigarOp,
    ListarItemsOp,
    Operacion,
    RegistrarActividadOp,
    ResponderOp,
    SugerirOp,
    parsear_fecha,
    validar_operacion,
)
from app.agent.tools import (
    agregar_item,
    agregar_item_receta,
    buscar_alimentos,
    eliminar_item_por_indice,
    listar_items,
    totales,
)
from app.assistant.capacidades import Estado, exigir
from app.core.cobertura import describir
from app.core.errors import NutritionError
from app.core.nutrition import calcular_balance, calcular_item
from app.estimation.fotos import Etiqueta, identificar_plato, leer_etiqueta
from app.estimation.guardar import preparar, preparar_importada
from app.estimation.motor import (
    Estimacion,
    Ingrediente,
    IngredienteMencionado,
    calcular,
    cantidad_mencionada,
    estimar,
    solo_mencionadas,
)
from app.extensions.gestor import GestorExtensiones
from app.extensions.reglas import (
    Evaluacion,
    MotorReglas,
    evaluar_receta,
    medidas_estimacion,
    nombres_registro,
)
from app.models.domain import (
    ActividadDia,
    ActividadHabitual,
    Alimento,
    ItemComida,
    Objetivos,
    Perfil,
    Receta,
    RegistroDiario,
)
from app.models.nutrientes import NUTRIENTES_EXTRA
from app.agent.investigacion import buscar_receta_web
from app.agent.tema import MENSAJE_FUERA_DE_TEMA, fuera_de_tema
from app.core.nutrition import calcular_receta
from app.core.cambios import proponer_cambios
from app.core.sugerencias import sugerir
from app.core.texto import raices
from app.models.domain import IngredienteReceta
from app.providers.base import (
    ProveedorError,
    ProveedorIA,
    admite_imagenes,
    es_local,
    nombre_de_modelo,
)
from app.research.motor import LITERATURA, investigar
from app.search import BuscadorAlimentos, BusquedaError, ResultadoBusqueda
from app.search.web import consultar_tavily
from app.storage.cache import CacheInvestigacion
from app.recetas_import.borrador import Borrador, cambiar_ingrediente, importar
from app.salud.informe import hoja_consulta, resumen_comida, resumen_habitos
from app.salud.registro import PRUEBAS, Medicion, RegistroSalud, reconocer
from app.salud.seguridad import aviso_presion, lleva_datos_de_salud, revisar, sin_datos_de_salud
from app.storage.fs import atomic_write_text
from app.storage.vault import Vault

# Palabras que no dicen de qué trata una pregunta sobre la guía.
_COMUNES = raices(
    "tengo puedo comer tomar como que cuanto cuanta cual es son mi mis me si no riñon riñones poliquistico "
    "poliquisticos enfermedad renal medico hoy dia muy mas para sobre debo quiero bueno malo"
)


def _texto_extras(cobertura: Mapping[str, Any]) -> str:
    """Frase con los nutrientes adicionales de los que se conoce algo."""
    partes = [
        f"{n.etiqueta.lower()} {describir(cobertura[n.campo], n.unidad)}"
        for n in NUTRIENTES_EXTRA
        if n.campo in cobertura and cobertura[n.campo].minimo is not None
    ]
    return f" Además: {'; '.join(partes)}." if partes else ""


@dataclass
class Resultado:
    """Resultado de una operación, listo para pintar en la interfaz."""

    mensaje: str = ""
    cambio: bool = False
    requiere_confirmacion: bool = False
    confirmacion: str | None = None
    datos: dict[str, Any] = field(default_factory=dict)
    operacion: Operacion | None = None
    registro: RegistroDiario | None = None
    error: str | None = None
    # Lo que puede recordar la IA en el siguiente turno, si no es el mensaje
    # tal cual. Vacío: el turno no se comparte.
    para_modelo: str | None = None


class AgentService:
    """Capa de servicios para la UI y la CLI."""

    def __init__(
        self,
        vault: Vault,
        proveedor: ProveedorIA | None = None,
        *,
        hoy: Callable[[], date] = date.today,
        buscador: BuscadorAlimentos | None = None,
        buscar_web: Callable[..., list[dict[str, str]]] = consultar_tavily,
        literatura: Mapping[str, Callable[..., list[Any]]] = LITERATURA,
        cache: CacheInvestigacion | None = None,
        extensiones: GestorExtensiones | None = None,
    ) -> None:
        self.vault = vault
        self.proveedor = proveedor
        self._hoy = hoy
        self.buscador = buscador or BuscadorAlimentos(proveedor=proveedor)
        # Búsqueda web en bruto (Tavily) para investigar y leer recetas.
        self._buscar_web = buscar_web
        # Europe PMC y PubMed; no necesitan clave.
        self._literatura = literatura
        self.cache = cache
        self._extensiones = extensiones

    # --- reglas de las extensiones ---
    def motor_reglas(self) -> MotorReglas | None:
        """Límites activos. Se calculan en local: nunca llegan a la IA."""
        if self._extensiones is None:
            return None
        return self._extensiones.motor(self.vault.read_perfil())

    def _reglas_dia(self, reg: RegistroDiario, motor: MotorReglas | None) -> list[Evaluacion]:
        if motor is None:
            return []
        nombres = nombres_registro(
            reg,
            {a.id: a for a in self.vault.read_alimentos()},
            {r.id: r for r in self.vault.read_recetas()},
        )
        return motor.evaluar_dia(
            totales(reg, self.vault), nombres, en_curso=reg.fecha == self.fecha_hoy()
        )

    def reglas_receta(self, id_: str) -> list[Evaluacion]:
        """Una porción frente a los límites activos."""
        motor = self.motor_reglas()
        receta = next((r for r in self.vault.read_recetas() if r.id == id_), None)
        if motor is None or receta is None:
            return []
        with self.vault.cache_lecturas():
            return evaluar_receta(motor, receta, self.vault)

    def cambios_receta(self, id_: str) -> list[dict[str, Any]]:
        """De dónde sale lo que excede un límite y qué lo bajaría."""
        motor = self.motor_reglas()
        receta = next((r for r in self.vault.read_recetas() if r.id == id_), None)
        if motor is None or receta is None:
            return []
        with self.vault.cache_lecturas():
            return proponer_cambios(receta, motor, self.vault)

    def reglas_estimacion(
        self, plato: str, ingredientes: list[Ingrediente], fecha: date | None = None
    ) -> list[Evaluacion]:
        """El plato frente a los límites; con ``fecha``, sumado a lo de ese día."""
        motor = self.motor_reglas()
        if motor is None:
            return []
        e = self.recalcular_estimacion(plato, ingredientes)
        nombres = [i.alimento or i.nombre for i in e.ingredientes]
        dia = totales(self.registro(fecha), self.vault) if fecha else None
        return motor.evaluar_porcion(medidas_estimacion(e), nombres, dia)

    def _nuevos_avisos(self, reg: RegistroDiario) -> str:
        """Lo que este cambio acaba de incumplir, para decirlo en el chat."""
        try:
            motor = self.motor_reglas()
            if motor is None:
                return ""
            antes = {
                (e.regla, e.tipo == "evitar" and e.detalle)
                for e in self._reglas_dia(self.registro(reg.fecha), motor)
                if e.estado == "supera"
            }
            return "".join(
                f"\n\n**{e.extension}:** "
                + (f"conviene evitar {e.detalle}." if e.tipo == "evitar" else f"{e.titulo.lower()}, {e.detalle}.")
                for e in self._reglas_dia(reg, motor)
                if e.estado == "supera" and (e.regla, e.tipo == "evitar" and e.detalle) not in antes
            )
        except (NutritionError, OSError, ValueError):
            return ""  # el registro no depende de esto; el panel mostrará el error

    def buscar_en_internet(
        self,
        consulta: str,
        *,
        consulta_en: str | None = None,
        web: bool = False,
    ) -> ResultadoBusqueda:
        """Busca un alimento fuera de la bóveda. Lanza BusquedaError si todo falla."""
        return self.buscador.buscar(consulta, consulta_en=consulta_en, web=web)

    # --- consultas ---
    def fecha_hoy(self) -> date:
        return self._hoy()

    def registro(self, fecha: date | None = None) -> RegistroDiario:
        fecha = fecha or self.fecha_hoy()
        return self.vault.read_registro(fecha) or RegistroDiario(fecha=fecha)

    def items(self, fecha: date | None = None) -> list[dict[str, Any]]:
        with self.vault.cache_lecturas():
            return listar_items(self.registro(fecha), self.vault)

    def items_crudos(self, fecha: date | None = None) -> list[dict[str, Any]]:
        """Items del día con cálculo tolerante a fallos.

        Un alimento o receta borrado deja un item irrecuperable. La UI
        necesita poder listarlo (y borrarlo) en lugar de romper la vista.
        """
        with self.vault.cache_lecturas():
            return self._items_crudos(fecha)

    def _items_crudos(self, fecha: date | None = None) -> list[dict[str, Any]]:
        reg = self.registro(fecha)
        salida: list[dict[str, Any]] = []
        for indice, item in enumerate(reg.items, start=1):
            entrada: dict[str, Any] = {
                "indice": indice,
                "ref_tipo": "receta" if item.receta_id else "alimento",
                "ref_id": item.receta_id or item.alimento_id,
                "cantidad": item.cantidad,
                "unidad": item.unidad.value,
                "etiqueta": item.etiqueta,
                "kcal": None,
                "proteina_g": None,
                "grasa_g": None,
                "carbo_g": None,
                "fuente": "desconocido",
                "error": None,
            }
            try:
                calc = calcular_item(item, self.vault)
                entrada.update(
                    {
                        "ref_tipo": calc.ref_tipo,
                        "ref_id": calc.ref_id,
                        "kcal": calc.nutrientes.kcal,
                        "proteina_g": calc.nutrientes.proteina_g,
                        "grasa_g": calc.nutrientes.grasa_g,
                        "carbo_g": calc.nutrientes.carbo_g,
                        "fuente": calc.fuente.value,
                    }
                )
            except NutritionError as exc:
                entrada["error"] = str(exc)
            salida.append(entrada)
        return salida

    def totales(self, fecha: date | None = None) -> Any:
        with self.vault.cache_lecturas():
            return totales(self.registro(fecha), self.vault)

    def resumen_dia(self, fecha: date | None = None) -> dict[str, Any]:
        """Datos listos para la tarjeta de 'Hoy' de la UI."""
        with self.vault.cache_lecturas():
            return self._resumen_dia(fecha)

    def _resumen_dia(self, fecha: date | None = None) -> dict[str, Any]:
        fecha = fecha or self.fecha_hoy()
        reg = self.vault.read_registro(fecha) or RegistroDiario(fecha=fecha)
        salida: dict[str, Any] = {
            "fecha": fecha.isoformat(),
            "items": [],
            "total": None,
            "cobertura": {},
            "fuente": "desconocido",
            "balance": None,
            "error": None,
            "reglas": [],
            "extensiones_danadas": self._extensiones.danadas_activas() if self._extensiones else [],
        }
        try:
            t = totales(reg, self.vault)
            salida["items"] = [it.model_dump(mode="json") for it in t.items]
            salida["total"] = t.total.model_dump(mode="json")
            salida["fuente"] = t.fuente.value
            salida["cobertura"] = {
                k: {**c.model_dump(mode="json"), "faltan": c.faltan}
                for k, c in t.cobertura.items()
            }
            salida["reglas"] = [
                e.model_dump(mode="json") for e in self._reglas_dia(reg, self.motor_reglas())
            ]
        except NutritionError as exc:
            salida["error"] = str(exc)
        salida["balance"] = self._balance(reg)
        return salida

    def historial(
        self, desde: date, hasta: date, *, max_dias: int = 366
    ) -> list[dict[str, Any]]:
        """Resumen por día en un rango, para tablas y gráficos."""
        if desde > hasta:
            desde, hasta = hasta, desde
        if (hasta - desde).days > max_dias:
            desde = hasta - timedelta(days=max_dias)
        out: list[dict[str, Any]] = []
        d = desde
        while d <= hasta:
            out.append(self.resumen_dia(d))
            d += timedelta(days=1)
        return out

    def perfil(self) -> Perfil | None:
        return self.vault.read_perfil()

    def objetivos(self) -> Objetivos | None:
        return self.vault.read_objetivos()

    def objetivos_del_dia(self) -> dict[str, Any]:
        """Objetivos con los que se compara el día: si una regla los contradice, manda ella."""
        objetivos, motor = self.vault.read_objetivos(), self.motor_reglas()
        notas: list[str] = []
        if objetivos and motor:
            objetivos, notas = motor.ajustar_objetivos(objetivos)
        return {"objetivos": objetivos.model_dump(mode="json") if objetivos else None, "notas": notas}

    def actividad(self) -> ActividadHabitual | None:
        return self.vault.read_actividad()

    def alimentos(self) -> list[Alimento]:
        return self.vault.read_alimentos()

    def recetas(self) -> list[Receta]:
        return self.vault.read_recetas()

    # --- proveedor de IA ---
    def estado_proveedor(self) -> dict[str, Any]:
        if self.proveedor is None:
            return {
                "proveedor": "ninguno",
                "modelo": None,
                "disponible": False,
                "error": "Sin proveedor de IA configurado (modo solo memoria).",
            }
        modelo = self.proveedor.model
        extra = {
            "admite_fotos": admite_imagenes(self.proveedor),
            "es_local": es_local(self.proveedor),
        }
        try:
            disponible = bool(self.proveedor.ping())
            error = None if disponible else "El proveedor no responde."
        except ProveedorError as exc:
            disponible = False
            error = str(exc)
        return {
            "proveedor": type(self.proveedor).__name__,
            "modelo": modelo,
            "disponible": disponible,
            "error": error,
            **extra,
        }

    def estado_capacidades(self) -> Estado:
        """Qué funciones están configuradas ahora. No consulta la red."""
        return Estado(
            ia=self.proveedor is not None,
            fotos=self.proveedor is not None and admite_imagenes(self.proveedor),
            web=self.buscador.web_disponible(),
            literatura=self.buscador.literatura_activa(),
            alimentos=self.buscador.fuentes_activas(),
        )

    def ejecutar_accion(self, operacion: dict[str, Any], fecha: date) -> Resultado:
        """Lanza la operación de un botón. Si escribe, solo la deja propuesta."""
        op = validar_operacion(operacion)
        capacidad = exigir(op.tipo, self.estado_capacidades())
        registro = self.registro(fecha)
        if not capacidad.escribe:
            return self.ejecutar(op, registro)
        dia = parsear_fecha(op.fecha, hoy=self.fecha_hoy()) if op.fecha else fecha
        op = op.model_copy(update={"fecha": dia.isoformat()})
        agregar = agregar_item if isinstance(op, AgregarItemOp) else agregar_item_receta
        ref = op.alimento_id if isinstance(op, AgregarItemOp) else op.receta_id
        # Se calcula sobre una copia: aquí no se guarda nada.
        previo = agregar(
            RegistroDiario(fecha=dia), ref, op.cantidad, unidad=op.unidad,
            etiqueta=op.etiqueta, vault=self.vault,
        )
        kcal = listar_items(previo, self.vault)[-1]["kcal"]
        cuando = "hoy" if dia == self.fecha_hoy() else f"el {dia.isoformat()}"
        texto = (
            f"¿Registrar {cuando} {self._describir_item(previo.items[-1])}"
            + (f" ({kcal:.0f} kcal)?" if kcal is not None else "?")
        )
        return Resultado(
            mensaje=texto, requiere_confirmacion=True, confirmacion=texto, operacion=op
        )

    def listar_modelos(self) -> list[str]:
        if self.proveedor is None:
            return []
        return [nombre_de_modelo(m) for m in self.proveedor.list_models()]

    def cambiar_modelo(self, modelo: str) -> str:
        if self.proveedor is None:
            raise ProveedorError("No hay proveedor de IA configurado.")
        self.proveedor = self.proveedor.with_model(modelo)
        return self.proveedor.model

    # --- agente ---
    def interpretar(
        self,
        mensaje: str,
        *,
        registro: RegistroDiario | None = None,
        historial: list[dict[str, Any]] | None = None,
    ) -> Operacion:
        if self.proveedor is None:
            raise ProveedorError(
                "No hay proveedor de IA configurado. Usa los comandos locales "
                "o configura un modelo en Ajustes."
            )
        return interpretar(
            mensaje,
            vault=self.vault,
            client=self.proveedor,
            registro=registro,
            hoy=self.fecha_hoy(),
            historial=historial,
        )

    def responder(
        self,
        mensaje: str,
        *,
        fecha: date | None = None,
        confirmado: bool = False,
        historial: list[dict[str, Any]] | None = None,
        modo: str = "auto",
        enviar_salud: bool = False,
    ) -> Resultado:
        """Interpreta y ejecuta un mensaje de lenguaje natural.

        Antes de la IA pasa el filtro de salud. ``enviar_salud`` es el permiso
        del usuario para enviar este mensaje aunque lleve datos de salud.

        ``historial`` son los últimos turnos de la conversación, para que el
        modelo entienda referencias como «agrégalos». ``modo`` (auto, web o
        profundo) solo cambia cómo se investiga; registrar comidas no varía.
        """
        previo = self._antes_de_la_ia(mensaje, fecha or self.fecha_hoy(), enviar_salud)
        if previo is not None:
            return previo
        if self.proveedor is not None and not es_local(self.proveedor):
            historial = sin_datos_de_salud(historial)
        reg = self.registro(fecha)
        op = self.interpretar(mensaje, registro=reg, historial=historial)
        if (
            not enviar_salud
            and isinstance(op, (InvestigarOp, BuscarRecetaWebOp, BuscarAlimentoOp))
            and self._es_de_salud(mensaje)
        ):
            # El modelo local lo ha leído, pero la consulta saldría a internet.
            return self._pedir_permiso(mensaje, "Para responder tendría que buscar en internet")
        if isinstance(op, InvestigarOp):
            # El modo es del usuario: se ignora el que haya puesto el modelo.
            op = op.model_copy(update={"modo": modo if modo in ("web", "profundo") else "auto"})
        if isinstance(op, EstimarComidaOp):
            op = self._solo_lo_dicho(op, mensaje, historial)
        return self._con_temas(mensaje, self.ejecutar(op, reg, confirmado=confirmado))

    # --- filtro de salud ---
    def _es_de_salud(self, mensaje: str) -> bool:
        activa = bool(self._extensiones and self._extensiones.de_salud())
        return lleva_datos_de_salud(mensaje, contexto_medico=activa)

    def _antes_de_la_ia(self, mensaje: str, fecha: date, enviar_salud: bool) -> Resultado | None:
        """Respuesta local, o ``None`` si el mensaje puede seguir su camino."""
        aviso = revisar(mensaje)
        paquetes = self._extensiones.de_salud() if self._extensiones else []
        medicion = reconocer(mensaje, fecha) if paquetes else None
        if aviso is not None or medicion is not None:
            texto = aviso.texto if aviso else f"¿Guardo en Salud **{medicion.nombre.lower()}: {medicion.cifra}**?"
            if aviso and aviso.tipo in ("farmaco", "analisis"):
                texto += self._guia(mensaje)
            datos: dict[str, Any] = {"tipo": aviso.tipo if aviso else "medicion"}
            if medicion is not None:
                datos["medicion"] = medicion.model_dump(mode="json", exclude={"id"})
            return Resultado(mensaje=texto, datos={"salud": datos}, para_modelo="")
        if enviar_salud or not self._es_de_salud(mensaje) or (
            self.proveedor is not None and es_local(self.proveedor)
        ):
            return None
        if self.proveedor is None:
            guia = self._guia(mensaje)
            return Resultado(mensaje=guia.strip(), datos={"salud": {"tipo": "guia"}}, para_modelo="") if guia else None
        return self._pedir_permiso(mensaje, "Tu IA no está en este equipo")

    def _pedir_permiso(self, mensaje: str, motivo: str) -> Resultado:
        return Resultado(
            mensaje=(
                f"**No he enviado tu mensaje: parece incluir datos de salud.** {motivo}, y el servicio que lo recibe "
                "podría conservarlos. Puedes quitar esa parte y preguntar solo por la comida, o enviarlo así."
                + self._guia(mensaje)
            ),
            datos={"salud": {"tipo": "permiso"}},
            para_modelo="",
        )

    def _guia(self, mensaje: str) -> str:
        """Lo que dicen sobre esto las guías instaladas, con su fuente."""
        buscadas = raices(mensaje) - _COMUNES
        halladas = []
        for p in self._extensiones.de_salud() if self._extensiones else []:
            for a in p.textos.guia:
                titulo = buscadas & raices(a.titulo)
                puntos = len(titulo) * 3 + len(buscadas & raices(a.texto))
                if puntos >= 3 or titulo:
                    halladas.append((puntos, a, p.fuentes[a.fuente]))
        halladas.sort(key=lambda t: -t[0])
        return "".join(
            f"\n\n**{a.titulo}** (guía de tu extensión)\n{a.texto}\n[{f.titulo} ({f.anio})]({f.url})"
            for _, a, f in halladas[:2]
        )

    def _con_temas(self, mensaje: str, r: Resultado) -> Resultado:
        """Añade el aviso de una extensión si el mensaje toca uno de sus temas."""
        motor = self.motor_reglas()
        avisos = motor.temas_de(mensaje) if motor else []
        if avisos:
            r.para_modelo = r.mensaje if r.para_modelo is None else r.para_modelo
            r.mensaje += "".join(f"\n\n**{e.extension}:** {e.texto} [{e.fuente}]({e.url})" for e in avisos)
        return r

    # --- salud ---
    @property
    def salud(self) -> RegistroSalud:
        return RegistroSalud(self.vault)

    def resumen_salud(self, fecha: date) -> dict[str, Any]:
        """Todo lo que muestra la vista Salud. Se calcula en el equipo."""
        salud, motor, perfil = self.salud, self.motor_reglas(), self.perfil()
        anio = salud.listar(fecha - timedelta(days=365), fecha)
        semana = [m for m in anio if m.fecha > fecha - timedelta(days=7)]

        def ver(lista: list[Medicion]) -> list[dict[str, Any]]:
            return [{**m.model_dump(mode="json"), "nombre": m.nombre, "cifra": m.cifra} for m in lista]

        return {
            "dia": ver([m for m in semana if m.fecha == fecha]),
            "presion": ver([m for m in anio if m.tipo == "presion"][-30:]),
            "peso": ver([m for m in anio if m.tipo == "peso"][-30:]),
            "analisis": ver([m for m in reversed(anio) if m.tipo == "analisis"][:60]),
            "semana": resumen_habitos(semana) + resumen_comida(self.vault, fecha - timedelta(days=6), fecha),
            "reglas": [e.model_dump(mode="json") for e in motor.evaluar_habitos(salud.habitos(fecha))] if motor else [],
            "peso_perfil": perfil.peso_kg if perfil else None,
            "extensiones": [p.manifiesto.nombre for p in self._extensiones.de_salud()] if self._extensiones else [],
            "pruebas": {k: {"nombre": n, "unidades": u} for k, (n, u) in PRUEBAS.items()},
        }

    def guardar_medicion(self, datos: dict[str, Any]) -> dict[str, Any]:
        m = Medicion.model_validate({k: v for k, v in datos.items() if k != "id"})
        if m.fecha > self.fecha_hoy():
            raise ValueError("La fecha no puede ser futura.")
        self.salud.agregar(m)
        return {
            "medicion": m.model_dump(mode="json"),
            "texto": f"{m.nombre}: {m.cifra}",
            "aviso": aviso_presion(m.valor, m.valor2) if m.tipo == "presion" else None,
        }

    def hoja_consulta(self, dias: int = 30, preguntas: str | None = None) -> str:
        paquetes = self._extensiones.de_salud() if self._extensiones else []
        return hoja_consulta(
            self.vault, self.salud, self.fecha_hoy(), max(7, min(180, int(dias))),
            paquetes=[(p, self._extensiones.respuestas(p)) for p in paquetes], preguntas=preguntas,
        )

    def guardar_hoja(self, dias: int = 30, preguntas: str | None = None) -> Path:
        ruta = self.salud.carpeta / f"consulta-{self.fecha_hoy().isoformat()}.md"
        atomic_write_text(ruta, self.hoja_consulta(dias, preguntas))
        return ruta

    def ejecutar(
        self,
        op: Operacion,
        registro: RegistroDiario | None = None,
        *,
        confirmado: bool = False,
    ) -> Resultado:
        """Ejecuta una operación validada.

        Si la operación requiere confirmación y ``confirmado`` es False,
        devuelve el resultado pendiente sin tocar la bóveda.
        """
        actual = registro or self.registro()
        hoy = self.fecha_hoy()

        if isinstance(op, AgregarItemOp):
            fecha = parsear_fecha(op.fecha, hoy=hoy)
            reg = self._registro_en(fecha, actual)
            reg = agregar_item(
                reg,
                op.alimento_id,
                op.cantidad,
                op.unidad,
                etiqueta=op.etiqueta,
                vault=self.vault,
            )
            calc = listar_items(reg, self.vault)[-1]
            return self._guardar(
                reg,
                mensaje=(
                    f"Agregado: {self._describir_item(reg.items[-1])} "
                    f"({self._fmt(calc['kcal'])} kcal)."
                ),
                datos={"item": calc},
            )

        if isinstance(op, AgregarRecetaOp):
            fecha = parsear_fecha(op.fecha, hoy=hoy)
            reg = self._registro_en(fecha, actual)
            reg = agregar_item_receta(
                reg,
                op.receta_id,
                op.cantidad,
                unidad=op.unidad,
                etiqueta=op.etiqueta,
                vault=self.vault,
            )
            calc = listar_items(reg, self.vault)[-1]
            return self._guardar(
                reg,
                mensaje=(
                    f"Agregado: {self._describir_item(reg.items[-1])} "
                    f"({self._fmt(calc['kcal'])} kcal)."
                ),
                datos={"item": calc},
            )

        if isinstance(op, EliminarItemOp):
            detalle = self._detalle_eliminacion(op, actual, hoy)
            descripcion = detalle.get("descripcion")
            texto = f"¿Eliminar el item {op.indice} del registro?"
            if descripcion:
                texto = f"¿Eliminar el item {op.indice}: {descripcion}?"
            return self._confirmar(
                op,
                texto,
                datos=detalle,
                confirmado=confirmado,
                accion=lambda: self._eliminar(op, actual, hoy),
            )

        if isinstance(op, ConsultarTotalesOp):
            fecha = parsear_fecha(op.fecha, hoy=hoy)
            reg = self._registro_en(fecha, actual)
            t = totales(reg, self.vault)
            return Resultado(
                mensaje=(
                    f"Totales de {fecha.isoformat()}: "
                    f"{self._fmt(t.total.kcal)} kcal, "
                    f"{self._fmt(t.total.proteina_g)} g proteína, "
                    f"{self._fmt(t.total.grasa_g)} g grasa, "
                    f"{self._fmt(t.total.carbo_g)} g carbohidratos."
                    + _texto_extras(t.cobertura)
                ),
                datos={
                    "fecha": fecha.isoformat(),
                    "totales": t.model_dump(mode="json"),
                },
                operacion=op,
            )

        if isinstance(op, ListarItemsOp):
            fecha = parsear_fecha(op.fecha, hoy=hoy)
            reg = self._registro_en(fecha, actual)
            items_calc = listar_items(reg, self.vault)
            return Resultado(
                mensaje=f"{len(items_calc)} item(s) el {fecha.isoformat()}.",
                datos={"fecha": fecha.isoformat(), "items": items_calc},
                operacion=op,
            )

        if isinstance(op, ConsultarAlimentosOp):
            encontrados = buscar_alimentos(self.vault, op.texto)
            return Resultado(
                mensaje=(
                    f"{len(encontrados)} alimento(s) coinciden con "
                    f"{op.texto!r}."
                ),
                datos={
                    "alimentos": [a.model_dump(mode="json") for a in encontrados]
                },
                operacion=op,
            )

        if isinstance(op, EditarItemOp):
            return self._confirmar(
                op,
                f"¿Confirmas la edición del item {op.indice}?",
                datos=self._detalle_edicion(op, actual, hoy),
                confirmado=confirmado,
                accion=lambda: self._editar(op, actual, hoy),
            )

        if isinstance(op, AltaAlimentoOp):
            alimento = self._alimento_desde_op(op)
            return self._confirmar(
                op,
                f"¿Confirmas el alta del alimento {alimento.nombre!r}?",
                datos={"alimento": alimento.model_dump(mode="json")},
                confirmado=confirmado,
                accion=lambda: self._alta(alimento),
            )

        if isinstance(op, RegistrarActividadOp):
            fecha = parsear_fecha(op.fecha, hoy=hoy)
            reg = self._registro_en(fecha, actual)
            if reg.actividad_dia is not None:
                return self._confirmar(
                    op,
                    "Ya hay actividad registrada para ese día. ¿Sobrescribir?",
                    datos={
                        "actividad_actual": reg.actividad_dia.model_dump(
                            mode="json"
                        ),
                        "actividad_nueva": op.model_dump(
                            mode="json", exclude={"tipo", "fecha"}
                        ),
                    },
                    confirmado=confirmado,
                    accion=lambda: self._registrar_actividad(op, reg),
                )
            return self._registrar_actividad(op, reg)

        if isinstance(op, ResponderOp):
            return Resultado(mensaje=op.mensaje, operacion=op)

        if isinstance(op, BuscarAlimentoOp):
            return self._buscar_en_internet(op)

        if isinstance(op, EstimarComidaOp):
            return self._estimar(op)

        if isinstance(op, InvestigarOp):
            return self._investigar(op)

        if isinstance(op, BuscarRecetaWebOp):
            return self._buscar_receta_web(op)

        if isinstance(op, SugerirOp):
            fecha = parsear_fecha(op.fecha, hoy=hoy)
            datos = self.sugerir(fecha, registro=self._registro_en(fecha, actual))
            return Resultado(
                mensaje=datos.pop("mensaje"),
                datos=datos,
                operacion=op,
                # El texto cita los límites activos; los botones, solo comida.
                para_modelo=(
                    "Sugerencias: " + "; ".join(a["etiqueta"] for a in datos["acciones"])
                    if self.motor_reglas() is not None else None
                ),
            )

        return Resultado(
            mensaje=f"Operación no soportada: {type(op).__name__}.",
            operacion=op,
            error="operacion_no_soportada",
        )

    # --- acciones internas ---
    def _registro_en(self, fecha: date, actual: RegistroDiario) -> RegistroDiario:
        if fecha == actual.fecha:
            return actual
        return self.registro(fecha)

    def _guardar(
        self, reg: RegistroDiario, *, mensaje: str, datos: dict[str, Any]
    ) -> Resultado:
        avisos = self._nuevos_avisos(reg)
        self.vault.write_registro(reg)
        return Resultado(
            mensaje=mensaje + avisos,
            para_modelo=mensaje if avisos else None,
            cambio=True,
            datos=datos,
            registro=reg,
        )

    def _confirmar(
        self,
        op: Operacion,
        texto: str,
        *,
        datos: dict[str, Any],
        confirmado: bool,
        accion: Callable[[], Resultado],
    ) -> Resultado:
        if not confirmado:
            return Resultado(
                mensaje=texto,
                requiere_confirmacion=True,
                confirmacion=texto,
                datos=datos,
                operacion=op,
            )
        resultado = accion()
        resultado.operacion = op
        return resultado

    def _eliminar(
        self, op: EliminarItemOp, actual: RegistroDiario, hoy: date
    ) -> Resultado:
        fecha = parsear_fecha(op.fecha, hoy=hoy)
        reg = eliminar_item_por_indice(
            self._registro_en(fecha, actual), op.indice
        )
        return self._guardar(
            reg,
            mensaje=f"Eliminado el item {op.indice}.",
            datos={"indice": op.indice},
        )

    def _describir_item(self, item: ItemComida) -> str:
        """Texto legible de un item, para confirmaciones y contexto."""
        if item.receta_id:
            receta = self.vault.get_receta(item.receta_id)
            base = f"receta {receta.nombre if receta else item.receta_id}"
        else:
            alimento = self.vault.get_alimento(item.alimento_id or "")
            base = alimento.nombre if alimento else (item.alimento_id or "?")
        texto = f"{item.cantidad:g} {item.unidad.value} de {base}"
        if item.etiqueta:
            texto += f" ({item.etiqueta})"
        return texto

    def _detalle_eliminacion(
        self, op: EliminarItemOp, actual: RegistroDiario, hoy: date
    ) -> dict[str, Any]:
        """Datos para que la UI confirme qué item exacto se va a borrar."""
        fecha = parsear_fecha(op.fecha, hoy=hoy)
        reg = self._registro_en(fecha, actual)
        detalle: dict[str, Any] = {
            "indice": op.indice,
            "fecha": fecha.isoformat(),
        }
        if 1 <= op.indice <= len(reg.items):
            item = reg.items[op.indice - 1]
            detalle["item"] = item.model_dump(mode="json")
            detalle["descripcion"] = self._describir_item(item)
        return detalle

    def _detalle_edicion(
        self, op: EditarItemOp, actual: RegistroDiario, hoy: date
    ) -> dict[str, Any]:
        fecha = parsear_fecha(op.fecha, hoy=hoy)
        reg = self._registro_en(fecha, actual)
        if op.indice < 1 or op.indice > len(reg.items):
            raise IndexError(
                f"Índice fuera de rango: {op.indice}. "
                f"Hay {len(reg.items)} item(s)."
            )
        item_actual = reg.items[op.indice - 1]
        item_nuevo = self._item_editado(item_actual, op)
        # Valida la conversión antes de confirmar.
        calcular_item(item_nuevo, self.vault)
        return {
            "indice": op.indice,
            "actual": item_actual.model_dump(mode="json"),
            "nuevo": item_nuevo.model_dump(mode="json"),
        }

    def _item_editado(self, item: ItemComida, op: EditarItemOp) -> ItemComida:
        update: dict[str, Any] = {}
        if op.cantidad is not None:
            update["cantidad"] = op.cantidad
        if op.unidad is not None:
            update["unidad"] = op.unidad
        if op.etiqueta is not None:
            update["etiqueta"] = op.etiqueta or None
        return item.model_copy(update=update)

    def _editar(
        self, op: EditarItemOp, actual: RegistroDiario, hoy: date
    ) -> Resultado:
        fecha = parsear_fecha(op.fecha, hoy=hoy)
        reg = self._registro_en(fecha, actual)
        if op.indice < 1 or op.indice > len(reg.items):
            raise IndexError(
                f"Índice fuera de rango: {op.indice}. "
                f"Hay {len(reg.items)} item(s)."
            )
        nuevos = list(reg.items)
        nuevos[op.indice - 1] = self._item_editado(nuevos[op.indice - 1], op)
        reg_nuevo = reg.model_copy(update={"items": nuevos})
        return self._guardar(
            reg_nuevo,
            mensaje=f"Item {op.indice} actualizado.",
            datos={
                "indice": op.indice,
                "item": reg_nuevo.items[op.indice - 1].model_dump(mode="json"),
            },
        )

    def _buscar_en_internet(self, op: BuscarAlimentoOp) -> Resultado:
        try:
            resultado = self.buscar_en_internet(
                op.consulta, consulta_en=op.consulta_en, web=op.en_la_web
            )
        except BusquedaError as exc:
            return Resultado(mensaje=str(exc), operacion=op, error="busqueda")
        datos = resultado.to_dict()
        datos["consulta_en"] = op.consulta_en
        # Cantidad que el usuario dijo haber comido, para ofrecer registrarla.
        datos["cantidad"] = op.cantidad
        datos["unidad"] = op.unidad.value if op.unidad else None
        if not resultado.candidatos:
            sugerencia = (
                " Prueba «Buscar también en la web»."
                if resultado.web_disponible and not resultado.web_usada
                else " Prueba con otro nombre o añádelo a mano en Alimentos."
            )
            return Resultado(
                mensaje=f"No encontré datos de {op.consulta!r}.{sugerencia}",
                operacion=op,
                datos=datos,
            )
        fuentes = sorted({c.fuente for c in resultado.candidatos})
        return Resultado(
            mensaje=(
                f"Encontré {len(resultado.candidatos)} opción(es) para "
                f"{op.consulta!r} ({', '.join(fuentes)}). Elige la que "
                "corresponda para guardarla; los valores son por 100 g o 100 ml."
            ),
            operacion=op,
            datos=datos,
        )

    # --- estimación de comidas ---
    @staticmethod
    def _solo_lo_dicho(
        op: EstimarComidaOp, mensaje: str, historial: list[dict[str, Any]] | None
    ) -> EstimarComidaOp:
        """Descarta cantidades que el usuario no escribió."""
        dicho = " ".join(
            [
                str(t.get("texto") or "")
                for t in (historial if isinstance(historial, list) else [])
                if isinstance(t, dict) and t.get("rol") == "usuario"
            ]
            + [mensaje]
        )
        return op.model_copy(
            update={
                "ingredientes": solo_mencionadas(op.ingredientes, dicho),
                "total_g": op.total_g
                if op.total_g and cantidad_mencionada(op.total_g, dicho)
                else None,
            }
        )

    def _estimar(self, op: EstimarComidaOp) -> Resultado:
        estimacion = estimar(
            op.plato,
            op.ingredientes,
            self.vault.read_alimentos(),
            buscar=self.buscar_en_internet,
            total_g=op.total_g,
        )
        return Resultado(
            mensaje=self._texto_estimacion(estimacion),
            operacion=op,
            datos={
                "estimacion": estimacion.model_dump(mode="json"),
                "etiqueta": op.etiqueta,
                "fecha": parsear_fecha(op.fecha, hoy=self.fecha_hoy()).isoformat()
                if op.fecha
                else None,
            },
        )

    @staticmethod
    def _texto_estimacion(e: Estimacion) -> str:
        kcal = e.total.get("kcal")
        if kcal is None:
            minimo = e.al_menos.get("kcal")
            if minimo is None:
                return f"No tengo datos suficientes para estimar «{e.plato}»."
            return f"«{e.plato}»: al menos {minimo:.0f} kcal; faltan datos de algún ingrediente."
        bajo, alto = e.rango["kcal"]
        if round(bajo) == round(alto):
            return f"«{e.plato}»: {kcal:.0f} kcal con las cantidades que indicaste."
        return f"«{e.plato}»: unas {kcal:.0f} kcal, entre {bajo:.0f} y {alto:.0f}."

    def leer_etiqueta(self, foto: str) -> Etiqueta:
        """Valores de una etiqueta, para que el usuario los compruebe."""
        return leer_etiqueta(foto, self.proveedor)

    def estimar_foto(self, foto: str) -> Resultado:
        """Ingredientes de la foto de un plato; las porciones se preguntan."""
        plato, ingredientes = identificar_plato(foto, self.proveedor)
        return self._estimar(
            EstimarComidaOp(tipo="estimar_comida", plato=plato, ingredientes=ingredientes)
        )

    def recalcular_estimacion(self, plato: str, ingredientes: list[Ingrediente]) -> Estimacion:
        """Vuelve a calcular la tarjeta tras editarla. Sin IA ni red."""
        return calcular(plato, ingredientes, self.vault.read_alimentos())

    def agregar_a_estimacion(
        self, plato: str, ingredientes: list[Ingrediente], nombre: str, receta: bool = False
    ) -> Estimacion:
        """Añade un ingrediente por su nombre, sin IA.

        En una receta entra crudo y sin cantidad supuesta: la escribe el usuario.
        """
        alimentos = self.vault.read_alimentos()
        nuevo = estimar(
            plato,
            [IngredienteMencionado(nombre=nombre.strip(), estado="crudo" if receta else None)],
            alimentos,
            buscar=self.buscar_en_internet,
            suponer=not receta,
        )
        return calcular(plato, [*ingredientes, *nuevo.ingredientes], alimentos)

    # --- recetas importadas ---
    def importar_receta(self, origen: str, contenido: str) -> Borrador:
        """Lee una receta del usuario. Devuelve un borrador; no guarda nada."""
        return importar(
            origen,
            contenido,
            proveedor=self.proveedor,
            alimentos=self.vault.read_alimentos(),
            buscar=self.buscar_en_internet,
        )

    def cambiar_ingrediente(
        self, plato: str, ingredientes: list[Ingrediente], indice: int, nombre: str
    ) -> Estimacion:
        """Empareja un ingrediente del borrador con otro alimento. Sin IA."""
        return cambiar_ingrediente(
            plato, ingredientes, indice, nombre, self.vault.read_alimentos(), self.buscar_en_internet
        )

    def guardar_receta_importada(
        self,
        nombre: str,
        porciones: float,
        ingredientes: list[Ingrediente],
        *,
        pasos: list[str],
        url: str | None = None,
    ) -> Resultado:
        """Guarda el borrador que confirmó el usuario."""
        alimentos = self.vault.read_alimentos()
        nuevos, receta = preparar_importada(
            nombre, porciones, ingredientes, alimentos, self.vault.read_recetas(), pasos=pasos, url=url
        )
        if nuevos:
            self.vault.write_alimentos([*alimentos, *nuevos])
        self.vault.add_receta(receta)
        return Resultado(
            mensaje=f"Receta «{receta.nombre}» guardada.",
            cambio=True,
            datos={
                "receta": receta.model_dump(mode="json"),
                "alimentos_nuevos": [a.nombre for a in nuevos],
            },
        )

    def guardar_estimacion(
        self,
        plato: str,
        ingredientes: list[Ingrediente],
        *,
        registrar: bool,
        fecha: date | None = None,
        etiqueta: str | None = None,
    ) -> Resultado:
        """Guarda la estimación confirmada como receta y, si se pide, la registra."""
        alimentos = self.vault.read_alimentos()
        estimacion = calcular(plato, ingredientes, alimentos)
        nuevos, receta = preparar(
            estimacion, alimentos, self.vault.read_recetas(), hoy=self.fecha_hoy()
        )
        if nuevos:
            self.vault.write_alimentos([*alimentos, *nuevos])
        self.vault.add_receta(receta)
        datos = {
            "receta": receta.model_dump(mode="json"),
            "alimentos_nuevos": [a.nombre for a in nuevos],
        }
        if not registrar:
            return Resultado(
                mensaje=f"Receta «{receta.nombre}» guardada.", cambio=True, datos=datos
            )
        reg = agregar_item_receta(
            self.registro(fecha), receta.id, 1.0, etiqueta=etiqueta, vault=self.vault
        )
        calc = listar_items(reg, self.vault)[-1]
        aprox = f" (unas {calc['kcal']:.0f} kcal)" if calc["kcal"] is not None else ""
        return self._guardar(
            reg,
            mensaje=f"Registrado: «{receta.nombre}»{aprox}.",
            datos={**datos, "item": calc},
        )

    # --- investigación y sugerencias ---
    def sugerir(
        self, fecha: date | None = None, *, registro: RegistroDiario | None = None
    ) -> dict[str, Any]:
        """Qué comer para cuadrar el día (sin IA: todo sale de la bóveda)."""
        reg = registro or self.registro(fecha)
        try:
            with self.vault.cache_lecturas():
                return sugerir(self.vault, reg, self.motor_reglas())
        except NutritionError as exc:
            return {
                "mensaje": f"No pude calcular tus totales de hoy: {exc}",
                "acciones": [],
                "faltan": None,
                "proactiva": False,
            }

    def _web_lista(self, op: Operacion, consulta: str) -> Resultado | None:
        """Resultado que corta la búsqueda (fuera de tema o sin web), o None."""
        if fuera_de_tema(consulta):
            return Resultado(mensaje=MENSAJE_FUERA_DE_TEMA, operacion=op)
        motivo = self.buscador.motivo_web_no_disponible()
        if motivo:
            return Resultado(mensaje=motivo, operacion=op, error="busqueda")
        return None

    def _investigar(self, op: InvestigarOp) -> Resultado:
        if fuera_de_tema(op.pregunta):
            return Resultado(mensaje=MENSAJE_FUERA_DE_TEMA, operacion=op)
        try:
            datos = investigar(
                op.pregunta,
                # Con la web desactivada en Configuración no se usa la clave.
                api_key=self.buscador.clave("tavily") if self.buscador.web_disponible() else None,
                proveedor=self.proveedor,
                buscar=self._buscar_web,
                consulta_en=op.consulta_en,
                tema=op.tema,
                modo=op.modo,
                literatura=self._literatura if self.buscador.literatura_activa() else {},
                cache=self.cache,
            )
        except BusquedaError as exc:
            return Resultado(mensaje=str(exc), operacion=op, error="busqueda")
        return Resultado(
            mensaje=datos.pop("respuesta"),
            datos={**datos, "investigacion": True},
            operacion=op,
        )

    def _buscar_receta_web(self, op: BuscarRecetaWebOp) -> Resultado:
        corte = self._web_lista(op, f"receta {op.consulta}")
        if corte is not None:
            return corte
        try:
            datos = buscar_receta_web(
                op.consulta,
                api_key=self.buscador.clave("tavily"),
                proveedor=self.proveedor,
                alimentos=self.vault.read_alimentos(),
                buscar=self._buscar_web,
            )
        except BusquedaError as exc:
            return Resultado(mensaje=str(exc), operacion=op, error="busqueda")
        receta = datos.get("receta")
        if receta is None:
            return Resultado(
                mensaje=f"No encontré una receta clara de «{op.consulta}». Prueba con otro nombre.",
                datos={"fuentes": datos["fuentes"], "avisos": datos["avisos"]},
                operacion=op,
            )
        receta["kcal_porcion"] = self._kcal_porcion(receta)
        receta["reglas"] = self._reglas_propuesta(receta)
        guardables = sum(1 for g in receta["ingredientes"] if g["alimento_id"] and g["cantidad"])
        lineas = [
            f"Encontré **{receta['nombre']}** en {receta['fuente']} [1]. "
            f"{guardables} de {len(receta['ingredientes'])} ingredientes ya están en tus alimentos."
        ]
        if receta["pasos"]:
            lineas.append("")
            lineas.extend(f"{i}. {paso}" for i, paso in enumerate(receta["pasos"], 1))
        return Resultado(
            mensaje="\n".join(lineas),
            datos={"receta": receta, "fuentes": datos["fuentes"], "avisos": datos["avisos"]},
            operacion=op,
        )

    def _reglas_propuesta(self, receta: dict[str, Any]) -> list[dict[str, Any]]:
        """La receta de la web frente a los límites, antes de guardarla."""
        motor = self.motor_reglas()
        if motor is None:
            return []
        usables = [g for g in receta["ingredientes"] if g["alimento_id"] and g["cantidad"] and g["unidad"]]
        try:
            propuesta = Receta(
                id="propuesta",
                nombre=receta["nombre"][:120],
                ingredientes=[
                    IngredienteReceta(alimento_id=g["alimento_id"], cantidad=g["cantidad"], unidad=g["unidad"])
                    for g in usables
                ],
                rendimiento_porciones=receta["porciones"] or 1.0,
                sin_contar=[(g["nombre"] or "?")[:120] for g in receta["ingredientes"] if g not in usables][:60],
            )
        except ValueError:
            return []
        return [e.model_dump(mode="json") for e in evaluar_receta(motor, propuesta, self.vault)]

    def _kcal_porcion(self, receta: dict[str, Any]) -> float | None:
        """Kcal por porción con los ingredientes que se pueden calcular.

        Solo se da si todos los ingredientes están emparejados y con cantidad;
        con una parte, la cifra engañaría.
        """
        ingredientes = receta["ingredientes"]
        if not ingredientes or not all(g["alimento_id"] and g["cantidad"] for g in ingredientes):
            return None
        try:
            calc = calcular_receta(
                Receta(
                    id="propuesta",
                    nombre=receta["nombre"],
                    ingredientes=[
                        IngredienteReceta(
                            alimento_id=g["alimento_id"], cantidad=g["cantidad"], unidad=g["unidad"]
                        )
                        for g in ingredientes
                    ],
                    rendimiento_porciones=receta["porciones"] or 1.0,
                ),
                self.vault,
            )
        except (NutritionError, ValueError):
            return None
        return calc.por_porcion.kcal

    def _alimento_desde_op(self, op: AltaAlimentoOp) -> Alimento:
        return op.a_alimento(a.id for a in self.vault.read_alimentos())

    def _alta(self, alimento: Alimento) -> Resultado:
        self.vault.add_alimento(alimento)
        return Resultado(
            mensaje=f"Alimento agregado: {alimento.nombre}.",
            cambio=True,
            datos={"alimento": alimento.model_dump(mode="json")},
        )

    def _registrar_actividad(
        self, op: RegistrarActividadOp, reg: RegistroDiario
    ) -> Resultado:
        act = ActividadDia(
            horas_trabajo=op.horas_trabajo,
            horas_de_pie=op.horas_de_pie,
            pasos=op.pasos,
            gimnasio=op.gimnasio,
            gimnasio_duracion_min=op.gimnasio_duracion_min,
            tipo_entrenamiento=op.tipo_entrenamiento,
            otros_deportes=op.otros_deportes,
            notas=op.notas,
        )
        reg_nuevo = reg.model_copy(update={"actividad_dia": act})
        balance = self._balance(reg_nuevo)
        return self._guardar(
            reg_nuevo,
            mensaje="Actividad del día registrada.",
            datos={
                "actividad_dia": act.model_dump(mode="json"),
                "balance": balance,
            },
        )

    def _balance(self, reg: RegistroDiario) -> dict[str, Any] | None:
        perfil = self.vault.read_perfil()
        if perfil is None:
            return None
        hab = self.vault.read_actividad() or ActividadHabitual()
        try:
            bal = calcular_balance(reg, perfil, hab, self.vault)
        except NutritionError as exc:
            return {"error": str(exc)}
        return bal.model_dump(mode="json")

    @staticmethod
    def _fmt(valor: Optional[float]) -> str:
        return "desconocido" if valor is None else f"{valor:.1f}"
