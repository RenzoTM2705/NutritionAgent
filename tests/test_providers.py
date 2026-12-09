"""Pruebas de los proveedores de IA y la fábrica."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
import requests

from app.config import AISettings, OllamaSettings, OpenAICompatSettings
from app.ollama_client import OllamaClient
from app.providers.factory import crear_proveedor
from app.providers.openai_compat import OpenAICompatibleClient
from app.settings_store import AjustesApp


def _resp(status: int = 200, payload: dict | None = None, text: str = "") -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status
    resp.ok = 200 <= status < 300
    if payload is not None:
        resp.json.return_value = payload
        resp.text = json.dumps(payload)
    else:
        resp.json.side_effect = json.JSONDecodeError("no json", "", 0)
        resp.text = text
    return resp


def _client(monkeypatch, resp, *, key: str = "sk-test", settings=None):
    session = MagicMock()
    session.request.return_value = resp
    monkeypatch.setattr(requests.Session, "request", session.request)
    return OpenAICompatibleClient(
        settings or OpenAICompatSettings(model="gpt-test"), api_key=key
    ), session


def test_base_url_solo_host_agrega_v1():
    s = OpenAICompatSettings(base_url="https://api.openai.com")
    assert s.base_url == "https://api.openai.com/v1"


def test_base_url_con_ruta_se_respeta():
    s = OpenAICompatSettings(base_url="https://openrouter.ai/api/v1/")
    assert s.base_url == "https://openrouter.ai/api/v1"


def test_base_url_de_panel_de_openrouter_se_corrige():
    s = OpenAICompatSettings(
        base_url="https://openrouter.ai/es/workspaces/default/keys/abc"
    )
    assert s.base_url == "https://openrouter.ai/api/v1"


def test_base_url_gemini_sin_ruta_openai_se_corrige():
    s = OpenAICompatSettings(
        base_url="https://generativelanguage.googleapis.com"
    )
    assert s.base_url == (
        "https://generativelanguage.googleapis.com/v1beta/openai"
    )


def test_openai_generate_construye_peticion(monkeypatch):
    client, session = _client(
        monkeypatch,
        _resp(200, {"choices": [{"message": {"content": "ok"}}]}),
    )
    assert client.generate("hola", options={"num_predict": 32}) == "ok"
    args, kwargs = session.request.call_args
    assert kwargs["headers"]["Authorization"] == "Bearer sk-test"
    assert kwargs["json"]["model"] == "gpt-test"
    assert kwargs["json"]["max_tokens"] == 32
    assert kwargs["json"]["messages"][0]["content"] == "hola"
    assert "response_format" not in kwargs["json"]


def test_openai_generate_json(monkeypatch):
    client, session = _client(
        monkeypatch,
        _resp(200, {"choices": [{"message": {"content": '{"a":1}'}}]}),
    )
    assert client.generate("hola", format_json=True) == '{"a":1}'
    _, kwargs = session.request.call_args
    assert kwargs["json"]["response_format"] == {"type": "json_object"}


def test_openai_sin_api_key_falla_antes_de_la_red(monkeypatch):
    client, session = _client(monkeypatch, _resp(200, {}), key="")
    with pytest.raises(Exception) as exc:
        client.generate("hola")
    assert "API Key" in str(exc.value)
    session.request.assert_not_called()


def test_openai_sin_clave_si_el_servidor_no_la_requiere(monkeypatch):
    settings = OpenAICompatSettings(
        model="local", requiere_api_key=False
    )
    session = MagicMock()
    session.request.return_value = _resp(
        200, {"choices": [{"message": {"content": "ok"}}]}
    )
    monkeypatch.setattr(requests.Session, "request", session.request)
    client = OpenAICompatibleClient(settings, api_key="")

    assert client.generate("hola") == "ok"
    _, kwargs = session.request.call_args
    assert "Authorization" not in kwargs["headers"]
    assert kwargs["headers"]["Content-Type"] == "application/json"
    assert client.api_key_configurada is True


def test_openai_http_error(monkeypatch):
    client, _ = _client(monkeypatch, _resp(401, text="invalid key"))
    with pytest.raises(Exception) as exc:
        client.generate("hola")
    assert "401" in str(exc.value)


def test_openai_timeout(monkeypatch):
    session = MagicMock()
    session.request.side_effect = requests.exceptions.Timeout("tarde")
    monkeypatch.setattr(requests.Session, "request", session.request)
    client = OpenAICompatibleClient(OpenAICompatSettings(), api_key="sk")
    with pytest.raises(Exception) as exc:
        client.generate("hola")
    assert "Timeout" in str(exc.value)


def test_openai_ping_sin_clave_explica_el_motivo(monkeypatch):
    client, session = _client(monkeypatch, _resp(200, {}), key="")
    with pytest.raises(Exception) as exc:
        client.ping()
    assert "API Key" in str(exc.value)
    session.request.assert_not_called()


def test_openai_ping_falso_si_no_responde(monkeypatch):
    session = MagicMock()
    session.request.side_effect = requests.exceptions.ConnectionError("caído")
    monkeypatch.setattr(requests.Session, "request", session.request)
    client = OpenAICompatibleClient(OpenAICompatSettings(), api_key="sk")
    assert client.ping() is False


def test_openai_list_models(monkeypatch):
    client, _ = _client(
        monkeypatch,
        _resp(200, {"data": [{"id": "m2", "owned_by": "x"}, {"id": "m1"}]}),
    )
    assert [m.id for m in client.list_models()] == ["m1", "m2"]


def test_openai_error_sin_choices(monkeypatch):
    client, _ = _client(monkeypatch, _resp(200, {"choices": []}))
    with pytest.raises(Exception) as exc:
        client.generate("hola")
    assert "choices" in str(exc.value)


def test_openai_acepta_contenido_en_partes(monkeypatch):
    client, _ = _client(
        monkeypatch,
        _resp(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": [
                                {"type": "text", "text": "ok"},
                                {"type": "text", "text": "!"},
                            ]
                        }
                    }
                ]
            },
        ),
    )
    assert client.generate("hola") == "ok!"


def test_openai_usa_reasoning_si_content_esta_vacio(monkeypatch):
    client, _ = _client(
        monkeypatch,
        _resp(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "reasoning": '{"tipo":"responder","mensaje":"hola"}',
                        }
                    }
                ]
            },
        ),
    )
    assert "responder" in client.generate("hola", format_json=True)


def test_openai_respuesta_vacia_explica_el_motivo(monkeypatch):
    client, _ = _client(
        monkeypatch, _resp(200, {"choices": [{"message": {"content": ""}}]})
    )
    with pytest.raises(Exception) as exc:
        client.generate("hola")
    assert "vacía" in str(exc.value)
    assert "razonamiento" in str(exc.value)


def test_openai_reconstruye_respuesta_sse(monkeypatch):
    texto = (
        'data: {"choices":[{"delta":{"content":"{\\"a\\":"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"1}"}}]}\n\n'
        "data: [DONE]\n\n"
    )
    client, _ = _client(monkeypatch, _resp(200, text=texto))
    assert client.generate("hola") == '{"a":1}'


def test_openai_respuesta_no_json_indica_el_tipo(monkeypatch):
    client, _ = _client(monkeypatch, _resp(200, text="<html>bloqueado</html>"))
    with pytest.raises(Exception) as exc:
        client.generate("hola")
    assert "no es JSON" in str(exc.value)
    assert "<html>" in str(exc.value)


def test_openai_reintenta_sin_response_format(monkeypatch):
    rechazo = _resp(400, text='{"error":"response_format no soportado"}')
    correcta = _resp(200, {"choices": [{"message": {"content": "ok"}}]})
    session = MagicMock()
    session.request.side_effect = [rechazo, correcta]
    monkeypatch.setattr(requests.Session, "request", session.request)
    client = OpenAICompatibleClient(
        OpenAICompatSettings(model="m"), api_key="sk-test"
    )

    assert client.generate("hola", format_json=True) == "ok"
    assert "response_format" not in session.request.call_args.kwargs["json"]


def test_factory_ollama():
    ajustes = AjustesApp(
        proveedor="ollama",
        ollama=OllamaSettings(model="qwen3"),
        openai=OpenAICompatSettings(),
    )
    assert isinstance(crear_proveedor(ajustes), OllamaClient)


def test_factory_openai(monkeypatch):
    monkeypatch.setattr(
        "app.providers.factory.leer_api_key", lambda proveedor: "sk-test"
    )
    ajustes = AjustesApp(
        proveedor="openai_compatible",
        ollama=OllamaSettings(),
        openai=OpenAICompatSettings(model="gpt-test"),
    )
    cliente = crear_proveedor(ajustes)
    assert isinstance(cliente, OpenAICompatibleClient)
    assert cliente.model == "gpt-test"


def test_ai_settings_a_partir_de_ajustes():
    ajustes = AjustesApp(proveedor="openai_compatible")
    ai = ajustes.a_ai_settings()
    assert isinstance(ai, AISettings)
    assert ai.proveedor == "openai_compatible"
