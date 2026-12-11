"""Fixtures comunes para las pruebas."""

from __future__ import annotations

import pytest

from app.config import OllamaSettings


@pytest.fixture(autouse=True)
def _aislar_ajustes(tmp_path, monkeypatch):
    """Cada prueba usa su propio directorio de ajustes, nunca el del usuario."""
    monkeypatch.setenv("NUTRICIONAGENT_SETTINGS_DIR", str(tmp_path / "config"))
    yield


@pytest.fixture
def ollama_settings() -> OllamaSettings:
    return OllamaSettings(
        host="http://localhost:11434",
        model="test:model",
        temperature=0.0,
        num_ctx=4096,
        keep_alive="5m",
        timeout_s=30.0,
    )
