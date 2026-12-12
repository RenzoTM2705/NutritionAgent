"""Pruebas del almacenamiento de credenciales (sin llavero real)."""

from __future__ import annotations

import pytest

from app.security import credentials


class _KeyringFalso:
    def __init__(self) -> None:
        self.datos: dict[tuple[str, str], str] = {}

    def get_password(self, servicio: str, usuario: str):
        return self.datos.get((servicio, usuario))

    def set_password(self, servicio: str, usuario: str, valor: str) -> None:
        self.datos[(servicio, usuario)] = valor

    def delete_password(self, servicio: str, usuario: str) -> None:
        self.datos.pop((servicio, usuario), None)


def test_sin_keyring_usa_variable_de_entorno(monkeypatch):
    monkeypatch.setattr(credentials, "_keyring", lambda: None)
    monkeypatch.setenv("NUTRICIONAGENT_API_KEY", "sk-env")
    assert credentials.leer_api_key("openai_compatible") == "sk-env"


def test_sin_keyring_y_sin_env(monkeypatch):
    monkeypatch.setattr(credentials, "_keyring", lambda: None)
    monkeypatch.delenv("NUTRICIONAGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert credentials.leer_api_key("openai_compatible") is None


def test_no_usa_openai_api_key_como_respaldo(monkeypatch):
    """Una clave de otra herramienta no debe viajar al proveedor remoto."""
    monkeypatch.setattr(credentials, "_keyring", lambda: None)
    monkeypatch.delenv("NUTRICIONAGENT_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-de-otra-herramienta")
    assert credentials.leer_api_key("openai_compatible") is None
    assert credentials.api_key_configurada("openai_compatible") is False


def test_guardar_sin_keyring_falla_con_mensaje_claro(monkeypatch):
    monkeypatch.setattr(credentials, "_keyring", lambda: None)
    with pytest.raises(credentials.CredentialError) as exc:
        credentials.guardar_api_key("openai_compatible", "sk-test")
    assert "keyring" in str(exc.value)


def test_guardar_leer_y_borrar_con_keyring(monkeypatch):
    fake = _KeyringFalso()
    monkeypatch.setattr(credentials, "_keyring", lambda: fake)
    credentials.guardar_api_key("openai_compatible", "  sk-secreta  ")
    assert credentials.leer_api_key("openai_compatible") == "sk-secreta"
    assert credentials.api_key_configurada("openai_compatible") is True
    credentials.borrar_api_key("openai_compatible")
    assert credentials.leer_api_key("openai_compatible") is None


def test_api_key_vacia_no_se_guarda(monkeypatch):
    fake = _KeyringFalso()
    monkeypatch.setattr(credentials, "_keyring", lambda: fake)
    with pytest.raises(credentials.CredentialError):
        credentials.guardar_api_key("openai_compatible", "   ")
