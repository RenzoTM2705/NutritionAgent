"""Memoria de la conversación del asistente.

Antes, cada mensaje llegaba solo al modelo: tras «busca 188 g de huevos
revueltos» y guardarlos, «agrégalos» se respondía con «¿qué agrego?».
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.agent.interpreter import (
    MAX_CARACTERES_TURNO,
    MAX_TURNOS_HISTORIAL,
    formatear_historial,
)
from app.agent.operations import AgregarItemOp, BuscarAlimentoOp
from app.models.domain import Alimento, Unidad
from app.search import BuscadorAlimentos
from app.services.agent_service import AgentService
from app.storage.vault import Vault

HOY = date(2026, 12, 12)


class _Modelo:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.prompts: list[str] = []
        self.model = "falso"

    def generate(self, prompt, **kw):
        self.prompts.append(prompt)
        r = self.respuestas.pop(0)
        return r if isinstance(r, str) else json.dumps(r)


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    data = tmp_path / "vault"
    data.mkdir()
    v = Vault(data, tmp_path / "backups", root_for_backup=tmp_path)
    v.add_alimento(
        Alimento(id="huevos-revueltos", nombre="Huevos revueltos", kcal_por_100=149.0)
    )
    return v


# --- formato del historial ---------------------------------------------


def test_sin_historial_no_hay_bloque():
    assert formatear_historial(None) == ""
    assert formatear_historial([]) == ""
    assert formatear_historial("no es una lista") == ""


def test_historial_con_roles_y_orden():
    bloque = formatear_historial(
        [
            {"rol": "usuario", "texto": "busca 188 g de huevos revueltos"},
            {"rol": "asistente", "texto": "Encontré 3 opciones."},
            {"rol": "sistema", "texto": "Se guardó «Huevos revueltos»."},
        ]
    )
    assert "CONVERSACIÓN RECIENTE" in bloque
    lineas = bloque.splitlines()[1:4]
    assert lineas == [
        "Usuario: busca 188 g de huevos revueltos",
        "Asistente: Encontré 3 opciones.",
        "Sistema: Se guardó «Huevos revueltos».",
    ]


def test_historial_recorta_turnos_y_texto_e_ignora_basura():
    largo = "x" * (MAX_CARACTERES_TURNO + 50)
    turnos = [{"rol": "usuario", "texto": f"mensaje {i}"} for i in range(10)]
    turnos += [{"rol": "intruso", "texto": "ignorar"}, "basura", {"rol": "asistente", "texto": largo}]
    bloque = formatear_historial(turnos)
    lineas = [ln for ln in bloque.splitlines() if ": " in ln]
    # Solo los últimos turnos válidos dentro de la ventana.
    assert len(lineas) <= MAX_TURNOS_HISTORIAL
    assert "intruso" not in bloque and "basura" not in bloque
    assert "mensaje 0" not in bloque  # lo más antiguo se descarta
    ultima = lineas[-1]
    assert ultima.startswith("Asistente: ") and ultima.endswith("…")
    assert len(ultima) <= len("Asistente: ") + MAX_CARACTERES_TURNO


# --- el historial llega al modelo --------------------------------------


def test_agregalos_se_entiende_con_el_historial(vault: Vault):
    """El caso reportado: el modelo ve qué se buscó y qué se guardó."""
    modelo = _Modelo(
        {"tipo": "agregar_item", "alimento_id": "huevos-revueltos", "cantidad": 188, "unidad": "g"}
    )
    service = AgentService(vault, modelo, hoy=lambda: HOY)
    historial = [
        {"rol": "usuario", "texto": "busca la tabla nutricional de 188 g de huevos revueltos"},
        {"rol": "asistente", "texto": "Encontré 3 opciones para 'huevos revueltos'."},
        {"rol": "sistema", "texto": "Se guardó el alimento «Huevos revueltos» (id: huevos-revueltos)."},
    ]
    res = service.responder("agrégalos", historial=historial)

    prompt = modelo.prompts[0]
    assert "188 g de huevos revueltos" in prompt
    assert "id: huevos-revueltos" in prompt
    assert prompt.index("--- CONVERSACIÓN RECIENTE") < prompt.index("Mensaje del usuario: agrégalos")
    assert res.cambio is True
    assert vault.read_registro(HOY).items[0].cantidad == 188


def test_sin_historial_el_prompt_no_cambia(vault: Vault):
    modelo = _Modelo({"tipo": "responder", "mensaje": "¿Qué agrego?"})
    AgentService(vault, modelo, hoy=lambda: HOY).responder("agrégalos")
    # La regla del prompt menciona la sección; el bloque en sí no aparece.
    assert "--- CONVERSACIÓN RECIENTE" not in modelo.prompts[0]


def test_el_historial_tambien_va_en_el_reintento(vault: Vault):
    # Primera respuesta inválida: el intérprete reintenta con el mismo historial.
    modelo = _Modelo("no es json", {"tipo": "responder", "mensaje": "ok"})
    AgentService(vault, modelo, hoy=lambda: HOY).responder(
        "agrégalos", historial=[{"rol": "usuario", "texto": "busca huevos revueltos"}]
    )
    assert len(modelo.prompts) == 2
    assert all("busca huevos revueltos" in p for p in modelo.prompts)


# --- la búsqueda recuerda la cantidad pedida ----------------------------


def test_busqueda_devuelve_la_cantidad_pedida(vault: Vault):
    buscador = BuscadorAlimentos(off=lambda t: [], usda=lambda en, **k: [], traducir=lambda t, p: None)
    service = AgentService(vault, hoy=lambda: HOY, buscador=buscador)
    res = service.ejecutar(
        BuscarAlimentoOp(
            tipo="buscar_alimento", consulta="huevos revueltos", cantidad=188, unidad=Unidad.G
        )
    )
    assert res.datos["cantidad"] == 188
    assert res.datos["unidad"] == "g"


def test_cantidad_invalida_se_rechaza():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        BuscarAlimentoOp(tipo="buscar_alimento", consulta="x", cantidad=0)


def test_registrar_la_cantidad_recordada(vault: Vault):
    """Lo que hace el botón «Registrar 188 g hoy» (sin pasar por el modelo)."""
    service = AgentService(vault, hoy=lambda: HOY)
    res = service.ejecutar(
        AgregarItemOp(tipo="agregar_item", alimento_id="huevos-revueltos", cantidad=188, unidad=Unidad.G)
    )
    assert "Huevos revueltos" in res.mensaje
    assert res.datos["item"]["kcal"] == pytest.approx(149 * 1.88)
