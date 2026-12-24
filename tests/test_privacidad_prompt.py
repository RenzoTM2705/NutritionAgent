"""Qué se envía a la IA: nada personal si el modelo no corre en este equipo."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.agent.interpreter import interpretar
from app.config import OllamaSettings, OpenAICompatSettings
from app.core.texto import raices
from app.models.domain import (
    ActividadHabitual,
    Alimento,
    ItemComida,
    Objetivos,
    Perfil,
    Receta,
    RegistroDiario,
    Sexo,
)
from app.ollama_client import OllamaClient
from app.prompts import cargar_prompt, version_prompt
from app.providers.base import es_local
from app.providers.openai_compat import OpenAICompatibleClient
from app.storage.vault import Vault


class _Proveedor:
    model = "falso"

    def __init__(self, respuesta: str, *, local: bool | None = None) -> None:
        self.respuesta = respuesta
        self.prompts: list[str] = []
        if local is not None:
            self.es_local = local

    def generate(self, prompt: str, **_: object) -> str:
        self.prompts.append(prompt)
        return self.respuesta


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    data = tmp_path / "vault"
    data.mkdir()
    v = Vault(data, tmp_path / "backups", root_for_backup=tmp_path)
    v.write_perfil(
        Perfil(nombre="Zutana", edad=47, peso_kg=83.7, altura_cm=171.3, sexo=Sexo.FEMENINO)
    )
    v.write_objetivos(Objetivos(peso_objetivo_kg=76.4, kcal_diarias=1873, proteina_g=97))
    v.write_actividad(ActividadHabitual(tipo_trabajo="soldadora"))
    v.add_alimento(Alimento(id="arroz", nombre="Arroz", kcal_por_100=131.7))
    return v


# Todo lo personal del perfil anterior, y los totales del día (131,7 kcal).
PERSONALES = ["Zutana", "47", "83.7", "171.3", "femenino", "76.4", "1873", "97", "soldadora", "131.7", "Perfil"]


@pytest.mark.parametrize("local", [None, False])
def test_al_proveedor_remoto_no_llega_ningun_dato_del_perfil(vault: Vault, local):
    prov = _Proveedor("no es json", local=local)  # fuerza también el reintento
    registro = RegistroDiario(fecha=date(2026, 12, 6), items=[ItemComida(alimento_id="arroz", cantidad=100)])
    interpretar("hola", vault=vault, client=prov, registro=registro, hoy=date(2026, 12, 6))
    assert len(prov.prompts) == 2
    for prompt in prov.prompts:
        contexto = prompt.split("--- CONTEXTO ---")[1]
        assert [d for d in PERSONALES if d in contexto] == []
        assert "1. 100 g de Arroz" in contexto  # hace falta para editar y borrar


def test_un_modelo_local_si_recibe_el_perfil(vault: Vault):
    prov = _Proveedor('{"tipo":"listar_items"}', local=True)
    interpretar("hola", vault=vault, client=prov)
    assert "Peso: 83.7 kg" in prov.prompts[0]


@pytest.mark.parametrize(
    ("url", "modelo", "esperado"),
    [
        ("http://localhost:11434/v1", "qwen3:4b", True),
        ("http://127.0.0.1:1234/v1", "local", True),
        ("http://localhost:11434/v1", "gpt-oss:120b-cloud", False),
        ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini", False),
        ("https://localhost.ejemplo.com/v1", "x", False),
        ("http://192.168.1.20:11434/v1", "x", False),
    ],
)
def test_es_local_api_compatible(url: str, modelo: str, esperado: bool):
    assert es_local(OpenAICompatibleClient(OpenAICompatSettings(base_url=url, model=modelo))) is esperado


@pytest.mark.parametrize(
    ("host", "modelo", "esperado"),
    [
        ("http://localhost:11434", "qwen3:4b", True),
        ("http://servidor:11434", "qwen3:4b", False),
        ("http://localhost:11434", "glm-5:cloud", False),
    ],
)
def test_es_local_ollama(host: str, modelo: str, esperado: bool):
    assert es_local(OllamaClient(OllamaSettings(host=host, model=modelo))) is esperado


def test_el_modelo_ve_los_alimentos_y_recetas_que_se_mencionan(vault: Vault):
    vault.write_alimentos([Alimento(id=f"a{i}", nombre=f"Producto {i}") for i in range(1, 60)] + [
        Alimento(id="tomate", nombre="Tomate"), Alimento(id="quinua", nombre="Quinua cocida"),
    ])
    vault.write_recetas([Receta(id=f"r{i}", nombre=f"Plato {i}") for i in range(30)] + [
        Receta(id="aji", nombre="Ají de gallina"),
    ])
    prov = _Proveedor('{"tipo":"agregar_item","alimento_id":"tomate","cantidad":120,"unidad":"g"}', local=False)
    op = interpretar("comí 120 g de tomates y aji de gallina", vault=vault, client=prov)
    assert op.alimento_id == "tomate"
    assert "tomate: Tomate" in prov.prompts[0]
    assert "aji: Ají de gallina" in prov.prompts[0]
    assert "quinua" not in prov.prompts[0].split("--- CONTEXTO ---")[1]

    # También los que se nombraron en turnos anteriores.
    interpretar("agrégala", vault=vault, client=prov, historial=[{"rol": "usuario", "texto": "¿y la quinua?"}])
    assert "quinua: Quinua cocida" in prov.prompts[1]


def test_raices_iguala_plurales_y_tildes():
    assert raices("Los tomates con ají") == raices("tomate aji")
    assert raices("nueces") != raices("arroz")


@pytest.mark.parametrize(
    "nombre", ["interprete", "responder_con_fuentes", "extraer_receta", "extraer_valores", "traducir_alimento"]
)
def test_prompts_versionados(nombre: str):
    assert version_prompt(nombre) >= 1
    assert "<!--" not in cargar_prompt(nombre)
