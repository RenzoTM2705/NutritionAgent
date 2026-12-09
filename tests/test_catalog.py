"""Pruebas del catálogo de proveedores y la detección por API Key."""

from __future__ import annotations

from app.providers.base import ModeloIA
from app.providers.catalog import (
    detectar_proveedor,
    proveedor_por_clave,
    sugerir_modelo,
)
from app.providers.openai_compat import OpenAICompatibleClient


def test_reconoce_openrouter_por_prefijo():
    proveedor = proveedor_por_clave("sk-or-v1-abc123")
    assert proveedor is not None
    assert proveedor.id == "openrouter"
    assert proveedor.base_url == "https://openrouter.ai/api/v1"


def test_reconoce_nvidia_por_prefijo():
    proveedor = proveedor_por_clave("nvapi-abc123")
    assert proveedor is not None
    assert proveedor.id == "nvidia"


def test_reconoce_openai_sin_confundir_con_openrouter():
    proveedor = proveedor_por_clave("sk-proj-abc123")
    assert proveedor is not None
    assert proveedor.id == "openai"


def test_clave_desconocida_no_adivina():
    assert proveedor_por_clave("clave-propia-123") is None


def test_sugerir_modelo_descarta_embeddings():
    modelos = ["text-embedding-3-small", "gpt-4o-mini"]
    assert sugerir_modelo(modelos) == "gpt-4o-mini"


def test_sugerir_modelo_respeta_el_actual():
    assert sugerir_modelo(["a", "b"], actual="b") == "b"


def test_sugerir_modelo_usa_preferido():
    modelos = ["otro", "nvidia/nemotron"]
    assert (
        sugerir_modelo(modelos, preferidos=("nvidia/nemotron",))
        == "nvidia/nemotron"
    )


def test_detectar_proveedor_usa_la_url_del_prefijo(monkeypatch):
    vistos: dict[str, str] = {}

    def fake_list(self):
        vistos["base"] = self._base
        return [
            ModeloIA(
                id="nvidia/nemotron-3-nano-30b-a3b:free",
                nombre="Nemotron",
            )
        ]

    monkeypatch.setattr(OpenAICompatibleClient, "list_models", fake_list)

    data = detectar_proveedor("sk-or-v1-abc123")

    assert vistos["base"] == "https://openrouter.ai/api/v1"
    assert data["proveedor"] == "openrouter"
    assert data["nombre"] == "OpenRouter"
    assert data["modelos"] == ["nvidia/nemotron-3-nano-30b-a3b:free"]
    assert data["modelo"] == "nvidia/nemotron-3-nano-30b-a3b:free"


def test_detectar_proveedor_exige_clave():
    import pytest

    with pytest.raises(Exception) as exc:
        detectar_proveedor("")
    assert "API Key" in str(exc.value)


def test_detectar_proveedor_traduce_nombre_visible(monkeypatch):
    def fake_list(self):
        return [
            ModeloIA(
                id="nvidia/nemotron-3-ultra-550b-a55b",
                nombre="Nemotron 3 Ultra",
            ),
            ModeloIA(id="openai/gpt-4o-mini", nombre="GPT-4o mini"),
        ]

    monkeypatch.setattr(OpenAICompatibleClient, "list_models", fake_list)

    data = detectar_proveedor(
        "sk-or-v1-abc", modelo_actual="Nemotron 3 Ultra"
    )
    assert data["modelo"] == "nvidia/nemotron-3-ultra-550b-a55b"
