"""API que expone la aplicación a la interfaz de escritorio.

pywebview convierte cada método público de esta clase en una función
JavaScript disponible en ``window.pywebview.api``. Todo devuelve un
sobre ``{ok: true, ...}`` o ``{ok: false, error}`` para que la UI nunca
se quede con una promesa rota.
"""

from __future__ import annotations

import base64
import os
from datetime import date, datetime
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from app.agent.operations import (
    AgregarItemOp,
    AgregarRecetaOp,
    EditarItemOp,
    EliminarItemOp,
    parsear_fecha,
    validar_operacion,
)
from app.assistant.capacidades import CAPACIDADES
from app.assistant.contextual import AsistenteContextual
from app.bootstrap import AppContext
from app.core.condimentos import es_condimento
from app.core.catalogo import id_unico, por_100
from app.core.reports import (
    generar_reporte_diario,
    generar_reporte_mensual,
    generar_reporte_semanal,
)
from app.extensions.paquete import MAX_PAQUETE, ExtensionError
from app.estimation.motor import Ingrediente
from app.recetas_import.borrador import MAX_INGREDIENTES_RECETA
from app.models.domain import (
    ActividadHabitual,
    Alimento,
    Objetivos,
    Perfil,
    Receta,
    Unidad,
    validar_unidad_base,
)
from app.providers.base import (
    ProveedorCuotaAgotada,
    ProveedorError,
    ProveedorModeloDePago,
    nombre_de_modelo,
)
from app.providers.catalog import detectar_proveedor
from app.providers.factory import crear_proveedor
from app.search import BusquedaError
from app.search.usda import buscar_en_usda
from app.search.web import consultar_tavily
from app.security.credentials import (
    SERVICIOS_BUSQUEDA,
    api_key_configurada,
    borrar_api_key,
    guardar_api_key,
    keyring_disponible,
    leer_api_key,
)
from app.models.nutrientes import CAMPOS_EXTRA_POR_100
from app.services import completar
from app.services.agent_service import Resultado
from app.settings_store import AjustesApp, AjustesAsistente, AjustesBusqueda, COLUMNAS_ALIMENTOS
from app.settings_store import guardar_ajustes as guardar_ajustes_en_disco

PROVEEDORES = {
    "ollama": "Ollama (local)",
    "openai_compatible": "API remota compatible",
    "ninguno": "Solo memoria (sin IA)",
}

def _servicio_busqueda(servicio: str) -> str:
    nombre = str(servicio or "").strip().lower()
    if nombre not in SERVICIOS_BUSQUEDA:
        raise ValueError(f"Servicio de búsqueda desconocido: {servicio!r}.")
    return nombre


_NUTRIENTES_POR_100 = (
    "kcal_por_100",
    "proteina_g_por_100",
    "grasa_g_por_100",
    "carbo_g_por_100",
    *CAMPOS_EXTRA_POR_100,
)


def _dump(obj: Any) -> Any:
    """Convierte modelos, fechas y resultados a JSON simple."""
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, list):
        return [_dump(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _dump(v) for k, v in obj.items()}
    return obj


def _conservar_estimacion(anterior: Receta, nueva: Receta) -> Receta:
    """Lo que el formulario no envía (origen, enlace, rangos…) no debe perderse.

    El rango solo sigue valiendo si la cantidad de ese ingrediente no cambió.
    """
    previos = {(i.alimento_id, i.cantidad, i.unidad): i for i in anterior.ingredientes}
    return nueva.model_copy(
        update={
            **{
                c: getattr(anterior, c)
                for c in ("origen", "confianza", "url", "pasos", "sin_contar", "al_gusto")
                if c not in nueva.model_fields_set
            },
            "ingredientes": [
                previos.get((i.alimento_id, i.cantidad, i.unidad), i) for i in nueva.ingredientes
            ],
        }
    )


def _paquete(contenido: str) -> bytes:
    if len(contenido) > MAX_PAQUETE * 4 // 3 + 200:
        raise ExtensionError("El paquete es demasiado grande (máximo 1 MB).")
    try:
        return base64.b64decode(contenido.rpartition(",")[2], validate=True)
    except ValueError as exc:
        raise ExtensionError("No se pudo leer el archivo.") from exc


class DesktopApi:
    """Métodos invocables desde React."""

    def __init__(self, ctx: AppContext) -> None:
        self._ctx = ctx
        self._asistente = AsistenteContextual(
            lambda: ctx.servicio,  # cambia al reconfigurar la IA
            activo=lambda: ctx.ajustes.sugerencias_proactivas,
            leer=lambda: ctx.ajustes.asistente,
            guardar=self._guardar_asistente,
        )

    def _guardar_asistente(self, asistente: AjustesAsistente) -> None:
        ajustes = self._ctx.ajustes.model_copy(update={"asistente": asistente})
        guardar_ajustes_en_disco(self._ctx.settings, ajustes)
        self._ctx.ajustes = ajustes

    # --- errores ---
    @staticmethod
    def _error(exc: Exception) -> dict[str, Any]:
        return {"ok": False, "error": str(exc) or type(exc).__name__}

    @staticmethod
    def _ok(**data: Any) -> dict[str, Any]:
        return {"ok": True, **data}

    def _safe(self, fn: Callable[[], Any]) -> dict[str, Any]:
        try:
            return self._ok(data=_dump(fn()))
        except (ValidationError, ValueError, OSError, RuntimeError, KeyError) as exc:
            return self._error(exc)
        except Exception as exc:  # proveedor, vault, cálculo…
            return self._error(exc)

    # --- estado general ---
    def estado(self) -> dict[str, Any]:
        return self._safe(
            lambda: {
                "fecha_hoy": self._ctx.servicio.fecha_hoy().isoformat(),
                "hay_perfil": self._ctx.servicio.perfil() is not None,
                "proveedor": self._ctx.servicio.estado_proveedor(),
                "data_dir": str(self._ctx.data_dir),
                "tema": self._ctx.ajustes.tema,
                "salud": bool(self._ctx.extensiones.de_salud()),
            }
        )

    def fecha_hoy(self) -> dict[str, Any]:
        return self._ok(data=self._ctx.servicio.fecha_hoy().isoformat())

    # --- resumen y registros ---
    def resumen_dia(self, fecha: str | None = None) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.resumen_dia(self._fecha(fecha)))

    def items(self, fecha: str | None = None) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.items(self._fecha(fecha)))

    def items_crudos(self, fecha: str | None = None) -> dict[str, Any]:
        """Items aunque alguno apunte a un alimento o receta ya borrados."""
        return self._safe(
            lambda: self._ctx.servicio.items_crudos(self._fecha(fecha))
        )

    def totales(self, fecha: str | None = None) -> dict[str, Any]:
        return self._safe(
            lambda: _dump(self._ctx.servicio.totales(self._fecha(fecha)))
        )

    # --- registro manual desde la UI ---
    def agregar_item(
        self,
        alimento_id: str,
        cantidad: float,
        unidad: str,
        etiqueta: str | None = None,
        fecha: str | None = None,
    ) -> dict[str, Any]:
        def accion():
            d = self._fecha(fecha)
            op = AgregarItemOp(
                tipo="agregar_item",
                alimento_id=alimento_id,
                cantidad=float(cantidad),
                unidad=Unidad(unidad),
                etiqueta=etiqueta or None,
                fecha=d.isoformat(),
            )
            resultado = self._ctx.servicio.ejecutar(
                op, self._ctx.servicio.registro(d)
            )
            return {"resultado": self._dump_resultado(resultado)}

        return self._safe(accion)

    def agregar_receta(
        self,
        receta_id: str,
        cantidad: float,
        etiqueta: str | None = None,
        fecha: str | None = None,
    ) -> dict[str, Any]:
        def accion():
            d = self._fecha(fecha)
            op = AgregarRecetaOp(
                tipo="agregar_receta",
                receta_id=receta_id,
                cantidad=float(cantidad),
                etiqueta=etiqueta or None,
                fecha=d.isoformat(),
            )
            resultado = self._ctx.servicio.ejecutar(
                op, self._ctx.servicio.registro(d)
            )
            return {"resultado": self._dump_resultado(resultado)}

        return self._safe(accion)

    def editar_item(
        self,
        indice: int,
        fecha: str | None = None,
        cantidad: float | None = None,
        unidad: str | None = None,
        etiqueta: str | None = None,
    ) -> dict[str, Any]:
        def accion():
            d = self._fecha(fecha)
            op = EditarItemOp(
                tipo="editar_item",
                indice=int(indice),
                cantidad=cantidad,
                unidad=Unidad(unidad) if unidad else None,
                etiqueta=etiqueta,
                fecha=d.isoformat(),
            )
            resultado = self._ctx.servicio.ejecutar(
                op, self._ctx.servicio.registro(d), confirmado=True
            )
            return {"resultado": self._dump_resultado(resultado)}

        return self._safe(accion)

    def eliminar_item(
        self, indice: int, fecha: str | None = None
    ) -> dict[str, Any]:
        def accion():
            d = self._fecha(fecha)
            op = EliminarItemOp(
                tipo="eliminar_item", indice=int(indice), fecha=d.isoformat()
            )
            resultado = self._ctx.servicio.ejecutar(
                op, self._ctx.servicio.registro(d), confirmado=True
            )
            return {"resultado": self._dump_resultado(resultado)}

        return self._safe(accion)

    def historial(self, desde: str, hasta: str) -> dict[str, Any]:
        return self._safe(
            lambda: self._ctx.servicio.historial(
                self._fecha(desde), self._fecha(hasta)
            )
        )

    # --- perfil ---
    def perfil(self) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.perfil())

    def guardar_perfil(self, payload: dict[str, Any]) -> dict[str, Any]:
        def accion():
            perfil = Perfil.model_validate(payload)
            self._ctx.vault.write_perfil(perfil)
            return perfil

        return self._safe(accion)

    def objetivos(self) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.objetivos())

    def objetivos_del_dia(self) -> dict[str, Any]:
        return self._safe(self._ctx.servicio.objetivos_del_dia)

    def guardar_objetivos(self, payload: dict[str, Any]) -> dict[str, Any]:
        def accion():
            obj = Objetivos.model_validate(payload)
            self._ctx.vault.write_objetivos(obj)
            return obj

        return self._safe(accion)

    def actividad(self) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.actividad())

    def guardar_actividad(self, payload: dict[str, Any]) -> dict[str, Any]:
        def accion():
            act = ActividadHabitual.model_validate(payload)
            self._ctx.vault.write_actividad(act)
            return act

        return self._safe(accion)

    # --- alimentos y recetas ---
    def alimentos(self) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.alimentos())

    def columnas_alimentos(self) -> dict[str, Any]:
        def accion():
            extra: list[str] = []
            for a in self._ctx.servicio.alimentos():
                for clave in a.extras:
                    if clave not in extra:
                        extra.append(clave)
            return {
                "base": list(COLUMNAS_ALIMENTOS),
                "extras": extra,
                "seleccionadas": self._ctx.ajustes.columnas_alimentos,
            }

        return self._safe(accion)

    def guardar_alimento(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Crea o edita un alimento.

        - Sin ``id``: alimento nuevo; el id se genera a partir del nombre y
          nunca reemplaza a otro alimento.
        - Con un ``id`` existente: edición. Los campos que el formulario no
          envía (marca, fuente, extras…) se conservan.
        - ``cantidad_referencia`` (opcional): los nutrientes vienen medidos
          para esa cantidad en g/ml y se guardan convertidos a 100 g/ml.
        """

        def accion():
            datos = dict(payload)
            actuales = self._ctx.vault.read_alimentos()
            id_ = str(datos.get("id") or "").strip()
            indice = next(
                (i for i, a in enumerate(actuales) if id_ and a.id == id_), None
            )

            cantidad = datos.pop("cantidad_referencia", None)
            if cantidad is not None:
                cantidad = float(cantidad)
                for campo in _NUTRIENTES_POR_100:
                    if campo in datos:
                        datos[campo] = por_100(datos[campo], cantidad)

            if indice is not None:
                base = actuales[indice].model_dump(mode="json")
                base.update(datos)
                datos = base
            elif not id_:
                datos["id"] = id_unico(
                    str(datos.get("nombre") or ""),
                    (a.id for a in actuales),
                    respaldo="alimento",
                )

            alimento = Alimento.model_validate(datos)
            validar_unidad_base(alimento.unidad_base)
            if indice is not None:
                actuales[indice] = alimento
            else:
                actuales.append(alimento)
            self._ctx.vault.write_alimentos(actuales)
            return alimento

        return self._safe(accion)

    def buscar_alimento_internet(self, consulta: str, web: bool = False) -> dict[str, Any]:
        """Busca valores nutricionales en USDA, Open Food Facts y, si se pide, la web.

        Solo se llama cuando el usuario pulsa «Buscar en internet» o «Buscar
        también en la web»; lo que se envía es el nombre buscado.
        """
        return self._safe(
            lambda: self._ctx.servicio.buscar_en_internet(consulta, web=bool(web)).to_dict()
        )

    def completar_alimento(self, id_: str, consulta: str | None = None) -> dict[str, Any]:
        """Opciones para rellenar los nutrientes que le faltan a un alimento.

        No guarda nada. Se busca por el nombre del alimento o por el texto o
        código de barras que indique el usuario.
        """

        def accion():
            alimento = self._alimento_existente(id_)
            texto = (consulta or "").strip() or alimento.nombre
            resultado = self._ctx.servicio.buscar_en_internet(texto)
            opciones = []
            for c in resultado.candidatos:
                propuesta = completar.proponer(alimento, c)
                if propuesta["valores"]:
                    opciones.append({**c.to_dict(), "propuesta": propuesta})
            return {
                "consulta": texto,
                "faltan": len(completar.campos_que_faltan(alimento)),
                "opciones": opciones,
                "avisos": list(resultado.avisos),
            }

        return self._safe(accion)

    def guardar_completado(
        self, id_: str, valores: dict[str, Any], origen: str = ""
    ) -> dict[str, Any]:
        """Guarda los datos confirmados. Nunca reemplaza un valor existente."""

        def accion():
            with self._ctx.vault.bloqueo_escritura(self._ctx.vault.alimentos_path):
                nuevo = completar.aplicar(self._alimento_existente(id_), valores, origen)
                self._ctx.vault.write_alimentos(
                    [nuevo if a.id == id_ else a for a in self._ctx.vault.read_alimentos()]
                )
            return nuevo

        return self._safe(accion)

    def _alimento_existente(self, id_: str) -> Alimento:
        alimento = self._ctx.vault.get_alimento(id_)
        if alimento is None:
            raise ValueError(f"No existe el alimento {id_!r}.")
        return alimento

    # --- ajustes de búsqueda ---
    def estado_busqueda(self) -> dict[str, Any]:
        def accion():
            b = self._ctx.ajustes.busqueda
            buscador = self._ctx.servicio.buscador
            return {
                "opciones": b.model_dump(mode="json"),
                "usda_clave": api_key_configurada("usda"),
                "tavily_clave": api_key_configurada("tavily"),
                "web_disponible": buscador.web_disponible(),
                "web_con_ia": buscador.web_con_ia(),
                "motivo_web": buscador.motivo_web_no_disponible(),
                "keyring_disponible": keyring_disponible(),
                "cache_entradas": self._ctx.servicio.cache.total() if self._ctx.servicio.cache else 0,
            }

        return self._safe(accion)

    def vaciar_cache_busqueda(self) -> dict[str, Any]:
        """Borra las páginas y artículos guardados al investigar."""

        def accion():
            if self._ctx.servicio.cache:
                self._ctx.servicio.cache.vaciar()
            return {"cache_entradas": 0}

        return self._safe(accion)

    def guardar_ajustes_busqueda(self, payload: dict[str, Any]) -> dict[str, Any]:
        def accion():
            busqueda = AjustesBusqueda.model_validate(payload)
            ajustes = self._ctx.ajustes.model_copy(update={"busqueda": busqueda})
            guardar_ajustes_en_disco(self._ctx.settings, ajustes)
            # Sin reconfigurar: el buscador lee las opciones en cada búsqueda.
            self._ctx.ajustes = ajustes
            return busqueda.model_dump(mode="json")

        return self._safe(accion)

    def guardar_clave_busqueda(self, servicio: str, clave: str) -> dict[str, Any]:
        def accion():
            guardar_api_key(_servicio_busqueda(servicio), clave)
            return {"configurada": True}

        return self._safe(accion)

    def borrar_clave_busqueda(self, servicio: str) -> dict[str, Any]:
        def accion():
            borrar_api_key(_servicio_busqueda(servicio))
            return {"configurada": False}

        return self._safe(accion)

    def probar_busqueda(self, servicio: str) -> dict[str, Any]:
        """Prueba una fuente con una consulta mínima (gasta 1 consulta)."""

        def accion():
            nombre = _servicio_busqueda(servicio)
            clave = leer_api_key(nombre)
            if nombre == "usda":
                buscar_en_usda("apple", api_key=clave, limite=1)
                return {"ok": True, "mensaje": "USDA responde correctamente."}
            if not clave:
                raise BusquedaError("Primero pega tu API Key de Tavily.")
            consultar_tavily("manzana", clave)
            return {"ok": True, "mensaje": "Tavily responde correctamente."}

        return self._safe(accion)

    def _referencias(self, tipo: str, id_: str) -> list[dict[str, Any]]:
        """Registros y recetas que usan un alimento o receta."""
        refs: list[dict[str, Any]] = []
        for fecha in self._ctx.vault.list_registros(
            date(2000, 1, 1), date(2100, 12, 31)
        ):
            try:
                reg = self._ctx.vault.read_registro(fecha)
            except Exception:
                continue
            if reg is None:
                continue
            for indice, item in enumerate(reg.items, start=1):
                coincide = (
                    item.alimento_id == id_
                    if tipo == "alimento"
                    else item.receta_id == id_
                )
                if not coincide:
                    continue
                refs.append(
                    {
                        "tipo": "registro",
                        "fecha": fecha.isoformat(),
                        "indice": indice,
                        "ref_tipo": tipo,
                        "ref_id": id_,
                        "cantidad": item.cantidad,
                        "unidad": item.unidad.value,
                        "etiqueta": item.etiqueta,
                    }
                )
        if tipo == "alimento":
            for receta in self._ctx.vault.read_recetas():
                for indice, ing in enumerate(receta.ingredientes, start=1):
                    if ing.alimento_id != id_:
                        continue
                    refs.append(
                        {
                            "tipo": "receta",
                            "receta_id": receta.id,
                            "nombre": receta.nombre,
                            "indice": indice,
                            "cantidad": ing.cantidad,
                            "unidad": ing.unidad.value,
                        }
                    )
        return refs

    def referencias_alimento(self, id_: str) -> dict[str, Any]:
        return self._safe(lambda: self._referencias("alimento", id_))

    def referencias_receta(self, id_: str) -> dict[str, Any]:
        return self._safe(lambda: self._referencias("receta", id_))

    def eliminar_alimento(self, id_: str, forzar: bool = False) -> dict[str, Any]:
        def accion():
            refs = self._referencias("alimento", id_)
            if refs and not forzar:
                return {"eliminado": False, "referencias": refs}
            return {
                "eliminado": self._ctx.vault.remove_alimento(id_),
                "referencias": refs,
            }

        return self._safe(accion)

    def recetas(self) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.recetas())

    def guardar_receta(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Crea o edita una receta. Sin ``id`` se genera desde el nombre."""

        def accion():
            datos = dict(payload)
            actuales = self._ctx.vault.read_recetas()
            if not str(datos.get("id") or "").strip():
                datos["id"] = id_unico(
                    str(datos.get("nombre") or ""),
                    (r.id for r in actuales),
                    respaldo="receta",
                )
            receta = Receta.model_validate(datos)
            if any(map(es_condimento, receta.sin_contar)):
                receta = receta.model_copy(update={
                    "sin_contar": [n for n in receta.sin_contar if not es_condimento(n)],
                    "al_gusto": [*receta.al_gusto, *filter(es_condimento, receta.sin_contar)],
                })
            for i, existente in enumerate(actuales):
                if existente.id == receta.id:
                    receta = _conservar_estimacion(existente, receta)
                    actuales[i] = receta
                    break
            else:
                actuales.append(receta)
            self._ctx.vault.write_recetas(actuales)
            return receta

        return self._safe(accion)

    # --- estimación de comidas ---
    @staticmethod
    def _ingredientes(lista: list[dict[str, Any]]) -> list[Ingrediente]:
        if not isinstance(lista, list) or len(lista) > MAX_INGREDIENTES_RECETA + 20:
            raise ValueError("La lista de ingredientes no es válida.")
        return [Ingrediente.model_validate(i) for i in lista]

    def leer_etiqueta(self, foto: str) -> dict[str, Any]:
        """Lee una etiqueta. Ni la foto ni los valores se guardan aquí."""
        return self._safe(lambda: self._ctx.servicio.leer_etiqueta(foto))

    def estimar_foto(self, foto: str) -> dict[str, Any]:
        return self._safe(
            lambda: {"resultado": self._turno_foto(self._ctx.servicio.estimar_foto(foto))}
        )

    def _turno_foto(self, resultado: Resultado) -> dict[str, Any]:
        self._asistente.usar("foto")
        return self._dump_resultado(resultado)

    def recalcular_estimacion(
        self, plato: str, ingredientes: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Recalcula la tarjeta de estimación. No usa la IA ni guarda nada."""
        return self._safe(
            lambda: self._ctx.servicio.recalcular_estimacion(
                plato, self._ingredientes(ingredientes)
            )
        )

    def agregar_a_estimacion(
        self, plato: str, ingredientes: list[dict[str, Any]], nombre: str, receta: bool = False
    ) -> dict[str, Any]:
        return self._safe(
            lambda: self._ctx.servicio.agregar_a_estimacion(
                plato, self._ingredientes(ingredientes), nombre, receta=bool(receta)
            )
        )

    # --- recetas importadas ---
    def importar_receta(self, origen: str, contenido: str) -> dict[str, Any]:
        """``origen``: texto, enlace, foto o archivo (data URL). No guarda nada."""
        def accion():
            borrador = self._ctx.servicio.importar_receta(origen, contenido)
            self._asistente.usar("importar")
            return borrador

        return self._safe(accion)

    def cambiar_ingrediente(
        self, plato: str, ingredientes: list[dict[str, Any]], indice: int, nombre: str
    ) -> dict[str, Any]:
        return self._safe(
            lambda: self._ctx.servicio.cambiar_ingrediente(
                plato, self._ingredientes(ingredientes), int(indice), nombre
            )
        )

    def guardar_receta_importada(self, payload: dict[str, Any]) -> dict[str, Any]:
        """El usuario confirmó el borrador."""
        return self._safe(
            lambda: {
                "resultado": self._dump_resultado(
                    self._ctx.servicio.guardar_receta_importada(
                        str(payload.get("nombre") or ""),
                        float(payload.get("porciones") or 0),
                        self._ingredientes(payload.get("ingredientes") or []),
                        pasos=[str(p) for p in payload.get("pasos") or []],
                        url=payload.get("url"),
                    )
                )
            }
        )

    def guardar_estimacion(
        self,
        plato: str,
        ingredientes: list[dict[str, Any]],
        registrar: bool = False,
        fecha: str | None = None,
        etiqueta: str | None = None,
    ) -> dict[str, Any]:
        """El usuario confirmó la tarjeta: crea la receta y, si pidió, la registra."""

        def accion():
            resultado = self._ctx.servicio.guardar_estimacion(
                plato,
                self._ingredientes(ingredientes),
                registrar=bool(registrar),
                fecha=self._fecha(fecha),
                etiqueta=etiqueta,
            )
            return {"resultado": self._dump_resultado(resultado)}

        return self._safe(accion)

    def eliminar_receta(self, id_: str, forzar: bool = False) -> dict[str, Any]:
        def accion():
            refs = self._referencias("receta", id_)
            if refs and not forzar:
                return {"eliminado": False, "referencias": refs}
            return {
                "eliminado": self._ctx.vault.remove_receta(id_),
                "referencias": refs,
            }

        return self._safe(accion)

    # --- chat ---
    def responder(
        self,
        mensaje: str,
        fecha: str | None = None,
        historial: list[dict[str, Any]] | None = None,
        modo: str = "auto",
        enviar_salud: bool = False,
    ) -> dict[str, Any]:
        def accion():
            resultado = self._ctx.servicio.responder(
                mensaje, fecha=self._fecha(fecha), historial=historial, modo=modo,
                enviar_salud=enviar_salud is True,
            )
            return {"resultado": self._turno(resultado, fecha)}

        return self._safe(accion)

    def _turno(self, resultado: Resultado, fecha: str | None) -> dict[str, Any]:
        """Resultado de un turno del chat con las acciones que conviene ofrecer."""
        op = resultado.operacion
        if resultado.registro is not None:
            dia = resultado.registro.fecha
        elif getattr(op, "fecha", None):
            dia = parsear_fecha(op.fecha, hoy=self._ctx.servicio.fecha_hoy())
        else:
            dia = self._fecha(fecha)
        if op is not None and not resultado.error:
            self._asistente.usar(op.tipo)
        acciones = self._asistente.acciones(resultado, dia)
        return {**self._dump_resultado(resultado), "acciones": _dump(acciones)}

    def ejecutar_accion(
        self, operacion: dict[str, Any], fecha: str | None = None, clave: str | None = None
    ) -> dict[str, Any]:
        """Botón sugerido. Lo que escribe vuelve pendiente de ``confirmar``."""

        def accion():
            resultado = self._ctx.servicio.ejecutar_accion(operacion, self._fecha(fecha))
            self._asistente.usar(str(operacion.get("tipo")), clave)
            return {"resultado": self._turno(resultado, fecha)}

        return self._safe(accion)

    def usar_funcion(self, destino: str, clave: str | None = None) -> dict[str, Any]:
        """El usuario abrió una pantalla desde un botón: ya no hace falta anunciarla."""

        def accion():
            if destino not in CAPACIDADES:
                raise ValueError(f"Destino desconocido: {destino!r}.")
            self._asistente.usar(destino, clave)
            return True

        return self._safe(accion)

    def descartar_sugerencias(self, claves: list[str]) -> dict[str, Any]:
        def accion():
            self._asistente.descartar(str(c)[:140] for c in list(claves)[:5])
            return True

        return self._safe(accion)

    def bienvenida(self, fecha: str | None = None) -> dict[str, Any]:
        """Propuesta del día y ejemplos para el chat vacío. Sin IA ni web."""
        return self._safe(
            lambda: self._asistente.bienvenida(self._fecha(fecha), datetime.now().hour)
        )

    def guardar_ejemplos_bienvenida(self, visibles: bool) -> dict[str, Any]:
        def accion():
            self._guardar_asistente(
                self._ctx.ajustes.asistente.model_copy(update={"ejemplos": bool(visibles)})
            )
            return bool(visibles)

        return self._safe(accion)

    def guardar_sugerencias_proactivas(self, activas: bool) -> dict[str, Any]:
        def accion():
            ajustes = self._ctx.ajustes.model_copy(
                update={
                    "sugerencias_proactivas": bool(activas),
                    # Al activarlas se empieza de cero: vuelve lo descartado.
                    **({"asistente": self._ctx.ajustes.asistente.model_copy(
                        update={"descartes": {}, "ejemplos": True}
                    )} if activas else {}),
                }
            )
            guardar_ajustes_en_disco(self._ctx.settings, ajustes)
            self._ctx.ajustes = ajustes
            return {"sugerencias_proactivas": ajustes.sugerencias_proactivas}

        return self._safe(accion)

    def confirmar(
        self, operacion: dict[str, Any], fecha: str | None = None
    ) -> dict[str, Any]:
        def accion():
            op = validar_operacion(operacion)
            registro = self._ctx.servicio.registro(self._fecha(fecha))
            resultado = self._ctx.servicio.ejecutar(
                op, registro, confirmado=True
            )
            if resultado.operacion is None:
                resultado.operacion = op
            return {"resultado": self._turno(resultado, fecha)}

        return self._safe(accion)

    def _dump_resultado(self, resultado: Resultado) -> dict[str, Any]:
        return {
            "mensaje": resultado.mensaje,
            "cambio": resultado.cambio,
            "requiere_confirmacion": resultado.requiere_confirmacion,
            "confirmacion": resultado.confirmacion,
            "datos": _dump(resultado.datos),
            "operacion": (
                resultado.operacion.model_dump(mode="json")
                if resultado.operacion is not None
                else None
            ),
            "error": resultado.error,
            "para_modelo": resultado.para_modelo,
        }

    # --- salud ---
    def salud(self, fecha: str | None = None) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.resumen_salud(self._fecha(fecha)))

    def guardar_medicion(self, datos: dict[str, Any]) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.guardar_medicion(dict(datos)))

    def borrar_medicion(self, id_: str, fecha: str) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.salud.borrar(id_, self._fecha(fecha)))

    def borrar_salud(self) -> dict[str, Any]:
        """Todas las mediciones, las hojas y sus copias. La interfaz lo confirma."""

        def accion():
            self._ctx.servicio.salud.borrar_todo()
            return True

        return self._safe(accion)

    def usar_peso(self, peso_kg: float) -> dict[str, Any]:
        """Pasa al perfil el peso medido: las metas por kg dependen de él."""

        def accion():
            perfil = self._ctx.servicio.perfil()
            if perfil is None:
                raise ValueError("Completa antes tu perfil.")
            nuevo = Perfil.model_validate({**perfil.model_dump(), "peso_kg": peso_kg})
            self._ctx.vault.write_perfil(nuevo)
            return nuevo

        return self._safe(accion)

    def hoja_consulta(self, dias: int = 30, preguntas: str | None = None) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.servicio.hoja_consulta(dias, preguntas))

    def guardar_hoja(self, dias: int = 30, preguntas: str | None = None) -> dict[str, Any]:
        return self._safe(lambda: str(self._ctx.servicio.guardar_hoja(dias, preguntas)))

    def cambios_receta(self, id_: str) -> dict[str, Any]:
        """Qué ingrediente pesa más en un límite y qué cambios lo bajarían."""
        return self._safe(lambda: self._ctx.servicio.cambios_receta(id_))

    # --- extensiones ---
    def extensiones(self) -> dict[str, Any]:
        return self._safe(self._listar_extensiones)

    def _listar_extensiones(self) -> dict[str, Any]:
        return self._ctx.extensiones.listar(self._ctx.servicio.perfil())

    def revisar_extension(self, contenido: str) -> dict[str, Any]:
        """Comprueba un ``.nutriext`` (base64) y lo describe, sin instalarlo."""
        return self._safe(lambda: self._ctx.extensiones.revisar(_paquete(contenido)))

    def instalar_extension(self, contenido: str, sha256: str) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.extensiones.instalar(_paquete(contenido), sha256))

    def activar_extension(self, id_: str, activa: bool, acepto: bool = False) -> dict[str, Any]:
        return self._safe(
            lambda: self._ctx.extensiones.activar(id_, bool(activa), acepto=acepto is True)
        )

    def responder_extension(self, id_: str, respuestas: dict[str, Any]) -> dict[str, Any]:
        return self._safe(lambda: self._ctx.extensiones.responder(id_, dict(respuestas)))

    def quitar_extension(self, id_: str, borrar_respuestas: bool = False) -> dict[str, Any]:
        def accion():
            self._ctx.extensiones.quitar(id_, bool(borrar_respuestas))
            return self._listar_extensiones()

        return self._safe(accion)

    def reglas_receta(self, id_: str) -> dict[str, Any]:
        """Una porción frente a los límites de las extensiones activas."""
        return self._safe(lambda: self._ctx.servicio.reglas_receta(id_))

    def reglas_estimacion(
        self, plato: str, ingredientes: list[dict[str, Any]], fecha: str | None = None
    ) -> dict[str, Any]:
        return self._safe(
            lambda: self._ctx.servicio.reglas_estimacion(
                plato, self._ingredientes(ingredientes), self._fecha(fecha) if fecha else None
            )
        )

    # --- reportes ---
    def reporte_diario(self, fecha: str | None = None) -> dict[str, Any]:
        def accion():
            d = self._fecha(fecha)
            r = generar_reporte_diario(d, self._ctx.vault, self._ctx.servicio.motor_reglas())
            path = self._ctx.vault.write_reporte_diario(r)
            return {"reporte": _dump(r), "archivo": str(path)}

        return self._safe(accion)

    def reporte_semanal(self, hasta: str | None = None) -> dict[str, Any]:
        def accion():
            from datetime import timedelta

            fin = self._fecha(hasta)
            r = generar_reporte_semanal(
                fin - timedelta(days=6), fin, self._ctx.vault, self._ctx.servicio.motor_reglas()
            )
            path = self._ctx.vault.write_reporte_semanal(r)
            return {"reporte": _dump(r), "archivo": str(path)}

        return self._safe(accion)

    def reporte_mensual(self, anio: int, mes: int) -> dict[str, Any]:
        def accion():
            r = generar_reporte_mensual(
                anio, mes, self._ctx.vault, self._ctx.servicio.motor_reglas()
            )
            path = self._ctx.vault.write_reporte_mensual(r)
            return {"reporte": _dump(r), "archivo": str(path)}

        return self._safe(accion)

    # --- ajustes ---
    def ajustes(self) -> dict[str, Any]:
        def accion():
            ajustes = self._ctx.ajustes
            return {
                "proveedor": ajustes.proveedor,
                "proveedores": PROVEEDORES,
                "ollama": ajustes.ollama.model_dump(mode="json"),
                "openai": ajustes.openai.model_dump(mode="json"),
                "tema": ajustes.tema,
                "columnas_alimentos": ajustes.columnas_alimentos,
                "carpeta_datos": str(self._ctx.data_dir),
                "aviso_privacidad_aceptado": ajustes.aviso_privacidad_aceptado,
                "sugerencias_proactivas": ajustes.sugerencias_proactivas,
                "keyring_disponible": keyring_disponible(),
                "api_key_requerida": ajustes.openai.requiere_api_key,
                "api_key_configurada": api_key_configurada(
                    "openai_compatible"
                ),
            }

        return self._safe(accion)

    def guardar_ajustes(self, payload: dict[str, Any]) -> dict[str, Any]:
        def accion():
            datos = dict(payload)
            # Varias vistas envían solo los campos que conocen; sin esto, las
            # opciones de búsqueda volverían a sus valores por defecto.
            datos.setdefault(
                "busqueda", self._ctx.ajustes.busqueda.model_dump(mode="json")
            )
            datos.setdefault(
                "sugerencias_proactivas", self._ctx.ajustes.sugerencias_proactivas
            )
            datos.setdefault(
                "asistente", self._ctx.ajustes.asistente.model_dump(mode="json")
            )
            ajustes = AjustesApp.model_validate(datos)
            self._ctx.guardar_ajustes(ajustes)
            return {
                "proveedor": self._ctx.ajustes.proveedor,
                "data_dir": str(self._ctx.data_dir),
            }

        return self._safe(accion)

    def guardar_api_key(self, api_key: str) -> dict[str, Any]:
        def accion():
            guardar_api_key("openai_compatible", api_key)
            self._ctx.reconfigurar()
            return {"configurada": True}

        return self._safe(accion)

    def borrar_api_key(self) -> dict[str, Any]:
        def accion():
            borrar_api_key("openai_compatible")
            self._ctx.reconfigurar()
            return {"configurada": False}

        return self._safe(accion)

    def probar_proveedor(
        self, overrides: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Prueba la conexión con los valores del formulario, sin guardarlos.

        ``overrides`` puede incluir ``proveedor``, ``ollama``, ``openai`` y
        ``api_key``. Si no se envía ``api_key`` se usa la del llavero.
        """

        def accion():
            ajustes = self._ajustes_de_prueba(overrides)
            proveedor = crear_proveedor(
                ajustes, api_key=self._clave_de_prueba(overrides, ajustes)
            )
            if proveedor is None:
                return {
                    "proveedor": "ninguno",
                    "modelo": None,
                    "disponible": False,
                    "error": (
                        "Sin proveedor de IA configurado "
                        "(modo solo memoria)."
                    ),
                }
            modelo = getattr(proveedor, "model", None)
            disponible = False
            error: str | None = None
            try:
                disponible = bool(proveedor.ping())
                if disponible and hasattr(proveedor, "has_model"):
                    if not proveedor.has_model(modelo or ""):
                        disponible = False
                        if ajustes.proveedor == "ollama":
                            error = (
                                f"El modelo '{modelo}' no está instalado en "
                                "Ollama."
                            )
                        else:
                            error = (
                                f"El modelo '{modelo}' no está disponible en "
                                "el proveedor. Pulsa Conectar para detectarlo."
                            )
                if disponible and ajustes.proveedor == "openai_compatible":
                    # Listar modelos no basta: un modelo de pago aparece en la
                    # lista y solo falla al usarlo. Una respuesta mínima lo aclara.
                    proveedor.check_model(modelo or "", timeout_s=30.0)
                if not disponible and error is None:
                    error = "El proveedor no responde."
            except ProveedorError as exc:
                disponible = False
                error = str(exc)
                de_pago = isinstance(exc, ProveedorModeloDePago)
            else:
                de_pago = False
            finally:
                proveedor.close()
            return {
                "proveedor": ajustes.proveedor,
                "modelo": modelo,
                "disponible": disponible,
                "error": error,
                "de_pago": de_pago,
            }

        return self._safe(accion)

    def verificar_modelo(
        self, modelo: str, overrides: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Comprueba que un modelo remoto responde con la clave actual.

        Hace una petición mínima (pocas palabras). Devuelve ``ok``,
        ``de_pago`` (el plan gratuito no lo incluye), ``cuota`` (límite
        superado, basta esperar) y ``error`` con el mensaje para el usuario.
        """

        def accion():
            ajustes = self._ajustes_de_prueba(overrides)
            proveedor = crear_proveedor(
                ajustes, api_key=self._clave_de_prueba(overrides, ajustes)
            )
            if proveedor is None or ajustes.proveedor != "openai_compatible":
                return {"modelo": modelo, "ok": True, "de_pago": False, "cuota": False, "error": None}
            try:
                proveedor.check_model(modelo, timeout_s=60.0)
                return {"modelo": modelo, "ok": True, "de_pago": False, "cuota": False, "error": None}
            except ProveedorError as exc:
                return {
                    "modelo": modelo,
                    "ok": False,
                    "de_pago": isinstance(exc, ProveedorModeloDePago),
                    "cuota": isinstance(exc, ProveedorCuotaAgotada),
                    "error": str(exc),
                }
            finally:
                proveedor.close()

        return self._safe(accion)

    def listar_modelos(
        self, overrides: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        def accion():
            ajustes = self._ajustes_de_prueba(overrides)
            proveedor = crear_proveedor(
                ajustes, api_key=self._clave_de_prueba(overrides, ajustes)
            )
            if proveedor is None:
                return []
            try:
                return [
                    nombre_de_modelo(m) for m in proveedor.list_models()
                ]
            finally:
                proveedor.close()

        return self._safe(accion)

    def detectar_conexion(
        self, api_key: str = "", overrides: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Identifica proveedor y modelos usando solo la API Key.

        Si ``api_key`` viene vacía se usa la guardada en el llavero. No
        persiste nada: la UI decide si guarda la clave y los ajustes.
        """

        def accion():
            clave = (api_key or "").strip() or (
                leer_api_key("openai_compatible") or ""
            )
            ajustes = self._ajustes_de_prueba(overrides)
            return detectar_proveedor(
                clave,
                base_url_actual=ajustes.openai.base_url,
                modelo_actual=ajustes.openai.model,
                timeout_s=min(float(ajustes.openai.timeout_s), 20.0),
            )

        return self._safe(accion)

    def _ajustes_de_prueba(
        self, overrides: dict[str, Any] | None
    ) -> AjustesApp:
        """Copia los ajustes actuales aplicando los cambios del formulario."""
        data = self._ctx.ajustes.model_dump(mode="json")
        if not overrides:
            return AjustesApp.model_validate(data)
        for clave in (
            "proveedor",
            "tema",
            "columnas_alimentos",
            "carpeta_datos",
            "aviso_privacidad_aceptado",
        ):
            if clave in overrides:
                data[clave] = overrides[clave]
        for grupo in ("ollama", "openai"):
            if isinstance(overrides.get(grupo), dict):
                data[grupo] = {**data[grupo], **overrides[grupo]}
        return AjustesApp.model_validate(data)

    @staticmethod
    def _clave_de_prueba(
        overrides: dict[str, Any] | None, ajustes: AjustesApp
    ) -> str | None:
        if ajustes.proveedor != "openai_compatible":
            return None
        if overrides and "api_key" in overrides:
            return str(overrides.get("api_key") or "").strip()
        return leer_api_key("openai_compatible")

    def cambiar_modelo(self, modelo: str) -> dict[str, Any]:
        def accion():
            nuevo = self._ctx.servicio.cambiar_modelo(modelo)
            if self._ctx.ajustes.proveedor == "ollama":
                self._ctx.ajustes.ollama.model = nuevo
            else:
                self._ctx.ajustes.openai.model = nuevo
            self._ctx.guardar_ajustes(self._ctx.ajustes)
            return {"modelo": nuevo}

        return self._safe(accion)

    # --- utilidades ---
    def abrir_carpeta_datos(self) -> dict[str, Any]:
        def accion():
            ruta = str(self._ctx.data_dir)
            if os.name == "nt":
                os.startfile(ruta)  # type: ignore[attr-defined]
            else:
                import subprocess

                subprocess.Popen(["xdg-open", ruta])
            return {"ruta": ruta}

        return self._safe(accion)

    def _fecha(self, valor: str | None) -> date:
        """Fecha de la UI con la misma validación que las operaciones."""
        return parsear_fecha(valor, hoy=self._ctx.servicio.fecha_hoy())
