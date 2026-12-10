"""Pruebas del arranque compartido (CLI y escritorio)."""

from __future__ import annotations

from pathlib import Path

from app.bootstrap import configurar_logging, construir_contexto
from app.config import AISettings, OllamaSettings, OpenAICompatSettings, Settings
from app.settings_store import AjustesApp, guardar_ajustes, ruta_ajustes


def _settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data" / "vault"
    data.mkdir(parents=True)
    ollama = OllamaSettings()
    openai = OpenAICompatSettings()
    return Settings(
        project_root=tmp_path,
        data_dir=data,
        log_level="WARNING",
        ollama=ollama,
        ai=AISettings(proveedor="ninguno", ollama=ollama, openai=openai),
    )


def test_contexto_modo_sin_ia(tmp_path: Path):
    ctx = construir_contexto(_settings(tmp_path))
    assert ctx.proveedor is None
    assert ctx.vault.data_dir == tmp_path / "data" / "vault"
    assert ctx.servicio.estado_proveedor()["proveedor"] == "ninguno"
    ctx.cerrar()


def test_guardar_ajustes_reconfigura_boveda(tmp_path: Path):
    ctx = construir_contexto(_settings(tmp_path))
    ctx.ajustes.carpeta_datos = str(tmp_path / "otra")
    ctx.guardar_ajustes(ctx.ajustes)
    assert ctx.vault.data_dir == tmp_path / "otra"
    assert (tmp_path / "otra").is_dir()
    assert ruta_ajustes(ctx.settings).exists()
    ctx.cerrar()


def test_configurar_logging_es_idempotente():
    configurar_logging("DEBUG")
    configurar_logging("INFO")


def test_ajustes_guardados_se_leen_al_arrancar(tmp_path: Path):
    settings = _settings(tmp_path)
    ajustes = AjustesApp(
        proveedor="ninguno", carpeta_datos=str(tmp_path / "elegida")
    )
    guardar_ajustes(settings, ajustes)
    ctx = construir_contexto(settings)
    assert ctx.vault.data_dir == tmp_path / "elegida"
    ctx.cerrar()


def test_settings_refleja_el_proveedor_efectivo(tmp_path: Path):
    settings = _settings(tmp_path)
    guardar_ajustes(
        settings, AjustesApp(proveedor="ninguno", tema="oscuro")
    )
    ctx = construir_contexto(settings)
    assert ctx.settings.ai.proveedor == "ninguno"
    assert ctx.ajustes.tema == "oscuro"
    ctx.cerrar()
