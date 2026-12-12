"""Pruebas de la capa de servicios sin interfaz."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.agent.operations import (
    AgregarItemOp,
    AltaAlimentoOp,
    EditarItemOp,
    EliminarItemOp,
    RegistrarActividadOp,
)
from app.core.errors import UnidadIncompatible
from app.models.domain import Alimento, ItemComida, RegistroDiario, Unidad
from app.providers.base import ProveedorError
from app.services.agent_service import AgentService
from app.storage.vault import Vault

HOY = date(2026, 12, 6)


class _ProveedorFalso:
    def __init__(self, respuestas: list[str] | None = None) -> None:
        self.respuestas = list(respuestas or [])
        self.model = "fake:1"
        self.prompts: list[str] = []

    def generate(self, prompt: str, **kwargs: Any) -> str:
        self.prompts.append(prompt)
        if self.respuestas:
            return self.respuestas.pop(0)
        return json.dumps({"tipo": "responder", "mensaje": "ok"})

    def list_models(self):
        return [{"name": "fake:1"}, {"name": "fake:2"}]

    def check_model(self, name: str, *, timeout_s: float = 60.0) -> None:
        return None

    def with_model(self, nuevo_modelo: str):
        nuevo = _ProveedorFalso()
        nuevo.model = nuevo_modelo
        return nuevo

    def ping(self) -> bool:
        return True

    def close(self) -> None:
        return None


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    data = tmp_path / "vault"
    data.mkdir()
    v = Vault(data, tmp_path / "backups", root_for_backup=tmp_path)
    v.add_alimento(
        Alimento(
            id="arroz",
            nombre="Arroz blanco cocido",
            kcal_por_100=130.0,
            proteina_g_por_100=2.7,
        )
    )
    return v


@pytest.fixture
def service(vault: Vault) -> AgentService:
    return AgentService(vault, _ProveedorFalso(), hoy=lambda: HOY)


def test_resumen_dia_vacio(service: AgentService):
    resumen = service.resumen_dia()
    assert resumen["fecha"] == HOY.isoformat()
    assert resumen["items"] == []
    assert resumen["fuente"] == "desconocido"
    assert resumen["error"] is None


def test_agregar_item_persiste(service: AgentService, vault: Vault):
    op = AgregarItemOp(
        tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.G
    )
    res = service.ejecutar(op)
    assert res.cambio is True
    assert "Agregado" in res.mensaje
    reg = vault.read_registro(HOY)
    assert reg is not None
    assert len(reg.items) == 1


def test_unidad_incompatible_no_se_guarda(service: AgentService, vault: Vault):
    op = AgregarItemOp(
        tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.ML
    )
    with pytest.raises(UnidadIncompatible):
        service.ejecutar(op)
    assert vault.read_registro(HOY) is None


def test_consultar_totales(service: AgentService):
    service.ejecutar(
        AgregarItemOp(
            tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.G
        )
    )
    from app.agent.operations import ConsultarTotalesOp

    res = service.ejecutar(ConsultarTotalesOp(tipo="consultar_totales"))
    assert "kcal" in res.mensaje
    assert res.datos["totales"]["total"]["kcal"] == pytest.approx(130.0)


def test_editar_requiere_confirmacion(service: AgentService, vault: Vault):
    servicio = service
    servicio.ejecutar(
        AgregarItemOp(
            tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.G
        )
    )
    op = EditarItemOp(tipo="editar_item", indice=1, etiqueta="cena")
    pendiente = servicio.ejecutar(op)
    assert pendiente.requiere_confirmacion is True
    assert pendiente.confirmacion
    assert vault.read_registro(HOY).items[0].etiqueta is None

    hecho = servicio.ejecutar(op, confirmado=True)
    assert hecho.cambio is True
    assert vault.read_registro(HOY).items[0].etiqueta == "cena"


def test_editar_a_unidad_incompatible_no_persiste(
    service: AgentService, vault: Vault
):
    service.ejecutar(
        AgregarItemOp(
            tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.G
        )
    )
    op = EditarItemOp(tipo="editar_item", indice=1, unidad=Unidad.ML)
    with pytest.raises(UnidadIncompatible):
        service.ejecutar(op, confirmado=True)
    assert vault.read_registro(HOY).items[0].unidad == Unidad.G


def test_eliminar_requiere_confirmacion(service: AgentService, vault: Vault):
    service.ejecutar(
        AgregarItemOp(
            tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.G
        )
    )
    op = EliminarItemOp(tipo="eliminar_item", indice=1)
    assert service.ejecutar(op).requiere_confirmacion is True
    assert len(vault.read_registro(HOY).items) == 1
    service.ejecutar(op, confirmado=True)
    assert len(vault.read_registro(HOY).items) == 0


def test_eliminar_confirma_con_alimento_y_cantidad(service: AgentService):
    service.ejecutar(
        AgregarItemOp(
            tipo="agregar_item",
            alimento_id="arroz",
            cantidad=100,
            unidad=Unidad.G,
            etiqueta="almuerzo",
        )
    )
    pendiente = service.ejecutar(
        EliminarItemOp(tipo="eliminar_item", indice=1)
    )
    assert pendiente.requiere_confirmacion is True
    assert "100 g" in (pendiente.confirmacion or "")
    assert "Arroz blanco cocido" in (pendiente.confirmacion or "")
    assert "almuerzo" in (pendiente.confirmacion or "")
    assert pendiente.datos["descripcion"] == "100 g de Arroz blanco cocido (almuerzo)"


def test_items_crudos_tolera_referencia_borrada(service: AgentService, vault: Vault):
    service.ejecutar(
        AgregarItemOp(
            tipo="agregar_item", alimento_id="arroz", cantidad=100, unidad=Unidad.G
        )
    )
    vault.remove_alimento("arroz")
    items = service.items_crudos()
    assert len(items) == 1
    assert items[0]["ref_id"] == "arroz"
    assert items[0]["kcal"] is None
    assert items[0]["error"]


def test_alta_alimento_requiere_confirmacion(service: AgentService, vault: Vault):
    op = AltaAlimentoOp(
        tipo="alta_alimento", id="quinoa", nombre="Quinoa cocida", kcal_por_100=120.0
    )
    pendiente = service.ejecutar(op)
    assert pendiente.requiere_confirmacion is True
    assert vault.get_alimento("quinoa") is None
    service.ejecutar(op, confirmado=True)
    assert vault.get_alimento("quinoa") is not None


def test_alta_alimento_sin_id_genera_uno_y_convierte_a_100(
    service: AgentService, vault: Vault
):
    op = AltaAlimentoOp(
        tipo="alta_alimento",
        nombre="Barra de granola",
        cantidad_referencia=40.0,
        kcal_por_100=180.0,
        proteina_g_por_100=4.0,
        grasa_g_por_100=None,
    )
    pendiente = service.ejecutar(op)
    assert pendiente.requiere_confirmacion is True
    assert "Barra de granola" in pendiente.confirmacion
    service.ejecutar(op, confirmado=True)
    guardado = vault.get_alimento("barra-de-granola")
    assert guardado is not None
    assert guardado.kcal_por_100 == pytest.approx(450.0)
    assert guardado.proteina_g_por_100 == pytest.approx(10.0)
    assert guardado.grasa_g_por_100 is None


def test_alta_alimento_sin_id_no_pisa_uno_existente(
    service: AgentService, vault: Vault
):
    op = AltaAlimentoOp(tipo="alta_alimento", nombre="Quinoa", kcal_por_100=120.0)
    service.ejecutar(op, confirmado=True)
    service.ejecutar(op, confirmado=True)
    assert vault.get_alimento("quinoa") is not None
    assert vault.get_alimento("quinoa-2") is not None


def _candidato(nombre: str, kcal: float):
    from app.search import CandidatoAlimento

    return CandidatoAlimento(
        nombre=nombre, marca="Marca", unidad_base="g", kcal_por_100=kcal,
        proteina_g_por_100=4.0, grasa_g_por_100=None, carbo_g_por_100=60.0,
        codigo="1", url=None,
    )


def _buscador(off=None, usda=None):
    """Buscador con fuentes falsas (sin red) y sin traducción automática."""
    from app.search import BuscadorAlimentos

    return BuscadorAlimentos(
        off=off or (lambda texto: []),
        usda=usda or (lambda en, **kw: []),
        traducir=lambda texto, proveedor: None,
    )


def test_buscar_alimento_devuelve_candidatos_sin_guardar(vault: Vault):
    from app.agent.operations import BuscarAlimentoOp

    consultas: list[tuple[str, str]] = []

    def off(texto):
        consultas.append(("off", texto))
        return [_candidato("Quinua", 363.0)]

    def usda(en, **kw):
        consultas.append(("usda", en))
        return []

    antes = [a.id for a in vault.read_alimentos()]
    service = AgentService(vault, hoy=lambda: HOY, buscador=_buscador(off, usda))
    res = service.ejecutar(
        BuscarAlimentoOp(tipo="buscar_alimento", consulta="quinua", consulta_en="quinoa")
    )
    assert sorted(consultas) == [("off", "quinua"), ("usda", "quinoa")]
    assert res.cambio is False
    assert res.datos["candidatos"][0]["nombre"] == "Quinua"
    assert "Open Food Facts" in res.datos["candidatos"][0]["notas"]
    assert [a.id for a in vault.read_alimentos()] == antes  # buscar no guarda


def test_buscar_alimento_error_de_red_no_rompe(vault: Vault):
    from app.agent.operations import BuscarAlimentoOp
    from app.search import BusquedaError

    def off(texto):
        raise BusquedaError("Sin conexión.")

    service = AgentService(vault, hoy=lambda: HOY, buscador=_buscador(off))
    res = service.ejecutar(BuscarAlimentoOp(tipo="buscar_alimento", consulta="x"))
    assert res.error == "busqueda"
    assert "Sin conexión." in res.mensaje


def test_responder_con_modelo_que_pide_buscar(vault: Vault):
    proveedor = _ProveedorFalso(['{"tipo":"buscar_alimento","consulta":"inca kola"}'])
    service = AgentService(
        vault,
        proveedor,
        hoy=lambda: HOY,
        buscador=_buscador(lambda t: [_candidato("Inca Kola", 42.0)]),
    )
    res = service.responder("cuántas calorías tiene la inca kola")
    assert res.datos["candidatos"][0]["kcal_por_100"] == 42.0


def test_actividad_sobrescribir_requiere_confirmacion(service: AgentService):
    primera = RegistrarActividadOp(
        tipo="registrar_actividad", pasos=8000, fecha=HOY.isoformat()
    )
    assert service.ejecutar(primera).cambio is True
    segunda = RegistrarActividadOp(
        tipo="registrar_actividad", pasos=12000, fecha=HOY.isoformat()
    )
    pendiente = service.ejecutar(segunda)
    assert pendiente.requiere_confirmacion is True
    hecho = service.ejecutar(segunda, confirmado=True)
    assert hecho.cambio is True
    assert hecho.datos["actividad_dia"]["pasos"] == 12000


def test_resumen_dia_reporta_registro_invalido(service: AgentService, vault: Vault):
    vault.write_registro(
        RegistroDiario(
            fecha=HOY,
            items=[ItemComida(alimento_id="arroz", cantidad=100, unidad=Unidad.ML)],
        )
    )
    resumen = service.resumen_dia()
    assert resumen["error"]
    # No lanza: la UI puede mostrar el problema y seguir abierta.
    assert resumen["total"] is None


def test_historial_cubre_el_rango(service: AgentService):
    filas = service.historial(date(2026, 12, 1), HOY)
    assert len(filas) == 6
    assert filas[0]["fecha"] == "2026-12-01"
    assert filas[-1]["fecha"] == HOY.isoformat()


def test_responder_usa_el_proveedor(vault: Vault):
    proveedor = _ProveedorFalso(
        [json.dumps({"tipo": "responder", "mensaje": "hola desde el modelo"})]
    )
    servicio = AgentService(vault, proveedor, hoy=lambda: HOY)
    res = servicio.responder("saluda")
    assert res.mensaje == "hola desde el modelo"
    assert proveedor.prompts


def test_sin_proveedor_no_interpreta(vault: Vault):
    servicio = AgentService(vault, None, hoy=lambda: HOY)
    with pytest.raises(ProveedorError):
        servicio.responder("hola")
    assert servicio.estado_proveedor()["proveedor"] == "ninguno"


def test_estado_y_cambio_de_modelo(vault: Vault):
    servicio = AgentService(vault, _ProveedorFalso(), hoy=lambda: HOY)
    estado = servicio.estado_proveedor()
    assert estado["disponible"] is True
    assert estado["modelo"] == "fake:1"
    assert servicio.listar_modelos() == ["fake:1", "fake:2"]
    assert servicio.cambiar_modelo("fake:2") == "fake:2"
