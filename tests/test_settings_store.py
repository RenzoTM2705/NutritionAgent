"""Pruebas de persistencia de ajustes de la aplicación."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import AISettings, OllamaSettings, OpenAICompatSettings, Settings
from app.settings_store import (
    AjustesApp,
    cargar_ajustes,
    guardar_ajustes,
    resolver_data_dir,
    ruta_ajustes,
)


def _settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data" / "vault"
    data.mkdir(parents=True)
    ollama = OllamaSettings(model="qwen3")
    openai = OpenAICompatSettings(model="gpt-test")
    return Settings(
        project_root=tmp_path,
        data_dir=data,
        ollama=ollama,
        ai=AISettings(proveedor="ollama", ollama=ollama, openai=openai),
    )


def test_defaults_si_no_hay_archivo(tmp_path: Path):
    s = _settings(tmp_path)
    ajustes = cargar_ajustes(s)
    assert ajustes.proveedor == "ollama"
    assert ajustes.ollama.model == "qwen3"
    assert ajustes.tema == "sistema"


def test_guardar_y_cargar(tmp_path: Path):
    s = _settings(tmp_path)
    ajustes = cargar_ajustes(s)
    ajustes.proveedor = "openai_compatible"
    ajustes.openai.model = "gpt-4o-mini"
    ajustes.openai.requiere_api_key = False
    ajustes.columnas_alimentos = ["nombre", "kcal_por_100"]
    path = guardar_ajustes(s, ajustes)
    assert path == ruta_ajustes(s)
    again = cargar_ajustes(s)
    assert again.proveedor == "openai_compatible"
    assert again.openai.model == "gpt-4o-mini"
    assert again.openai.requiere_api_key is False
    assert again.columnas_alimentos == ["nombre", "kcal_por_100"]


def test_archivo_corrupto_se_aparta_y_usa_defaults(tmp_path: Path):
    s = _settings(tmp_path)
    path = ruta_ajustes(s)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{ esto no es json", encoding="utf-8")
    ajustes = cargar_ajustes(s)
    assert ajustes.proveedor == "ollama"
    assert not path.exists()
    assert list(path.parent.glob("settings.roto-*.json"))


def test_carpeta_datos_relativa_y_absoluta(tmp_path: Path):
    s = _settings(tmp_path)
    ajustes = AjustesApp(carpeta_datos="mi-boveda")
    assert resolver_data_dir(s, ajustes) == (tmp_path / "mi-boveda").resolve()
    otra = tmp_path / "otra"
    ajustes.carpeta_datos = str(otra)
    assert resolver_data_dir(s, ajustes) == otra
    ajustes.carpeta_datos = None
    assert resolver_data_dir(s, ajustes) == s.data_dir


def test_ajustes_fuera_de_la_carpeta_de_datos(tmp_path: Path):
    s = _settings(tmp_path)
    path = ruta_ajustes(s)
    assert s.data_dir not in path.parents
    assert path == tmp_path / "config" / "settings.json"


def test_migra_settings_antiguo_junto_a_los_datos(tmp_path: Path):
    s = _settings(tmp_path)
    antigua = s.data_dir.parent / "settings.json"
    antigua.parent.mkdir(parents=True, exist_ok=True)
    antigua.write_text(
        json.dumps({"proveedor": "ninguno", "tema": "oscuro"}),
        encoding="utf-8",
    )
    ajustes = cargar_ajustes(s)
    assert ajustes.proveedor == "ninguno"
    assert ajustes.tema == "oscuro"
    assert ruta_ajustes(s).exists()
    # La copia antigua no se borra: el usuario decide qué hacer con ella.
    assert antigua.exists()


def test_ajustes_no_contienen_api_key(tmp_path: Path):
    s = _settings(tmp_path)
    ajustes = cargar_ajustes(s)
    datos = ajustes.model_dump(mode="json")
    raw = json.dumps(datos)

    def _claves(obj):
        if isinstance(obj, dict):
            for clave, valor in obj.items():
                yield clave
                yield from _claves(valor)
        elif isinstance(obj, list):
            for valor in obj:
                yield from _claves(valor)

    assert "api_key" not in set(_claves(datos))
    assert "sk-" not in raw
