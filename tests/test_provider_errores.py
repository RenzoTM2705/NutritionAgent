"""Errores de proveedores: modelo de pago, cuota agotada y clave inválida."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.config import OpenAICompatSettings
from app.providers.base import (
    ProveedorClaveInvalida,
    ProveedorCuotaAgotada,
    ProveedorHTTPError,
    ProveedorModeloDePago,
)
from app.providers.catalog import detectar_proveedor
from app.providers.errores import error_http, es_modelo_de_pago
from app.providers.openai_compat import OpenAICompatibleClient

URL_GOOGLE = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

# Formas reales de las respuestas de Google AI Studio (resumidas).
GOOGLE_PAGO = json.dumps(
    [
        {
            "error": {
                "code": 429,
                "message": (
                    "You exceeded your current quota, please check your plan and billing details. "
                    "Quota exceeded for metric: generativelanguage.googleapis.com/"
                    "generate_content_free_tier_requests, limit: 0, model: gemini-2.5-pro"
                ),
                "status": "RESOURCE_EXHAUSTED",
            }
        }
    ]
)
GOOGLE_LIMITE = json.dumps(
    {
        "error": {
            "code": 429,
            "message": (
                "You exceeded your current quota, please check your plan and billing details. "
                "Quota exceeded for metric: generate_content_free_tier_requests, limit: 10, "
                "model: gemini-2.5-flash. Please retry in 21s."
            ),
            "status": "RESOURCE_EXHAUSTED",
        }
    }
)
GOOGLE_CLAVE = json.dumps(
    {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}
)


def test_google_limit_cero_es_de_pago():
    assert es_modelo_de_pago(429, GOOGLE_PAGO)
    exc = error_http(429, GOOGLE_PAGO, URL_GOOGLE, "models/gemini-2.5-pro")
    assert isinstance(exc, ProveedorModeloDePago)
    assert "de pago" in str(exc) and "gemini-2.5-pro" in str(exc) and "Google AI Studio" in str(exc)


def test_google_limite_normal_es_cuota_no_pago():
    exc = error_http(429, GOOGLE_LIMITE, URL_GOOGLE, "gemini-2.5-flash")
    assert isinstance(exc, ProveedorCuotaAgotada)
    assert not isinstance(exc, ProveedorModeloDePago)


def test_clave_invalida():
    assert isinstance(error_http(400, GOOGLE_CLAVE, URL_GOOGLE), ProveedorClaveInvalida)
    assert isinstance(error_http(401, "{}", "https://api.openai.com/v1/models"), ProveedorClaveInvalida)


def test_openrouter_402_es_de_pago():
    body = json.dumps({"error": {"code": 402, "message": "This request requires more credits"}})
    assert isinstance(error_http(402, body, "https://openrouter.ai/api/v1/chat/completions", "x"), ProveedorModeloDePago)


def test_otros_errores_siguen_siendo_http():
    exc = error_http(500, "boom", URL_GOOGLE, "m")
    assert type(exc) is ProveedorHTTPError
    assert exc.status_code == 500


class _Resp:
    def __init__(self, status: int, data: Any) -> None:
        self.status_code = status
        self.ok = status < 400
        self._data = data
        self.text = data if isinstance(data, str) else json.dumps(data)
        self.headers = {"Content-Type": "application/json"}

    def json(self) -> Any:
        return json.loads(self.text)


class _Sesion:
    def __init__(self, respuestas: dict[str, _Resp]) -> None:
        self.respuestas = respuestas
        self.cuerpos: list[Any] = []

    def request(self, method: str, url: str, *, headers: dict, json: Any = None, timeout: float) -> _Resp:  # noqa: A002
        self.cuerpos.append(json)
        modelo = (json or {}).get("model", "")
        return self.respuestas.get(modelo) or self.respuestas[url.rsplit("/", 1)[-1]]

    def close(self) -> None:
        return None


def test_check_model_lanza_de_pago_con_nombre_del_modelo():
    sesion = _Sesion({"models/gemini-2.5-pro": _Resp(429, GOOGLE_PAGO)})
    cliente = OpenAICompatibleClient(
        OpenAICompatSettings(base_url="https://generativelanguage.googleapis.com/v1beta/openai", model="x"),
        api_key="clave-falsa",
        session=sesion,  # type: ignore[arg-type]
    )
    with pytest.raises(ProveedorModeloDePago, match="gemini-2.5-pro"):
        cliente.check_model("models/gemini-2.5-pro")


def test_detectar_filtra_modelos_que_no_conversan(monkeypatch: pytest.MonkeyPatch):
    lista = {
        "data": [
            {"id": "models/gemini-2.5-flash"},
            {"id": "models/gemini-2.5-pro"},
            {"id": "models/text-embedding-004"},
            {"id": "models/imagen-4.0-generate-001"},
            {"id": "models/veo-3.0-generate-001"},
            {"id": "models/gemini-2.5-flash-preview-tts"},
            {"id": "models/gemini-live-2.5-flash"},
        ]
    }
    sesion = _Sesion({"models": _Resp(200, lista)})
    monkeypatch.setattr("app.providers.openai_compat.requests.Session", lambda: sesion)
    datos = detectar_proveedor("AIza-clave-falsa")
    assert datos["proveedor"] == "gemini"
    assert datos["modelos"] == ["models/gemini-2.5-flash", "models/gemini-2.5-pro"]
    assert datos["modelo"] == "models/gemini-2.5-flash"


def test_clave_nueva_de_google_se_reconoce():
    from app.providers.catalog import proveedor_por_clave

    assert proveedor_por_clave("AQ.Ab8RN6-ejemplo").id == "gemini"
    assert proveedor_por_clave("AIzaSy-ejemplo").id == "gemini"


def test_no_se_prueba_la_url_guardada_de_otro_proveedor():
    from app.providers.catalog import urls_candidatas

    urls = [u for _, u in urls_candidatas("AQ.ejemplo", base_url_actual="https://openrouter.ai/api/v1")]
    assert urls == ["https://generativelanguage.googleapis.com/v1beta/openai"]
    # Una clave sin prefijo conocido no se prueba contra OpenRouter.
    assert urls_candidatas("clave-rara", base_url_actual="https://openrouter.ai/api/v1") == []
    # Una URL propia (no del catálogo) sí se prueba.
    assert [u for _, u in urls_candidatas("clave-rara", base_url_actual="http://localhost:1234/v1")] == [
        "http://localhost:1234/v1"
    ]


def test_reintenta_cuando_el_proveedor_esta_saturado():
    from types import SimpleNamespace

    from app.config import OpenAICompatSettings
    from app.providers.openai_compat import OpenAICompatibleClient

    respuestas = [
        SimpleNamespace(ok=False, status_code=503, text='{"error":{"code":503}}'),
        SimpleNamespace(ok=True, status_code=200, text="{}"),
    ]
    sesion = SimpleNamespace(request=lambda *a, **k: respuestas.pop(0))
    cliente = OpenAICompatibleClient(
        OpenAICompatSettings(base_url="https://ejemplo.test/v1", model="m", requiere_api_key=False),
        session=sesion,
    )
    esperas = []
    cliente._dormir = esperas.append
    assert cliente._request("GET", "/models").status_code == 200
    assert esperas == [1.5]


def test_el_error_de_usda_no_muestra_la_clave():
    from types import SimpleNamespace

    import pytest

    from app.search.base import BusquedaError
    from app.search.usda import buscar_en_usda

    resp = SimpleNamespace(status_code=400, json=lambda: {}, text="")
    sesion = SimpleNamespace(get=lambda *a, **k: resp)
    with pytest.raises(BusquedaError) as exc:
        buscar_en_usda("egg", api_key="CLAVE-SECRETA-123", session=sesion)
    assert "CLAVE-SECRETA-123" not in str(exc.value)
    assert "HTTP 400" in str(exc.value)
