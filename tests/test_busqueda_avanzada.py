"""Búsqueda avanzada: USDA, traducción, web (Tavily + extracción) y agregador.

Ninguna prueba usa la red ni el llavero real del sistema.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import requests

from app.search import BuscadorAlimentos, BusquedaError, CandidatoAlimento, OpcionesBusqueda
from app.search.traduccion import traducir_a_ingles, traducir_con_diccionario
from app.search.usda import DEMO_KEY, URL_BUSQUEDA, buscar_en_usda
from app.search.web import URL_TAVILY, aparece, buscar_en_web, consultar_tavily, extraer_valores


# --- utilidades -----------------------------------------------------------


class _Resp:
    def __init__(self, data=None, status=200):
        self._data = data if data is not None else {}
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._data


class _Sesion:
    def __init__(self, resp):
        self.resp = resp
        self.llamadas = []

    def _responder(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw))
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp

    def get(self, url, **kw):
        return self._responder("GET", url, **kw)

    def post(self, url, **kw):
        return self._responder("POST", url, **kw)


class _Modelo:
    """Proveedor de IA falso: devuelve respuestas fijas y guarda los prompts."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.prompts = []

    def generate(self, prompt, **kw):
        self.prompts.append(prompt)
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r)


def _cand(nombre, fuente="Open Food Facts", kcal=100.0):
    return CandidatoAlimento(
        nombre=nombre, marca=None, unidad_base="g", kcal_por_100=kcal,
        proteina_g_por_100=None, grasa_g_por_100=None, carbo_g_por_100=None,
        codigo=None, url=None, fuente=fuente,
    )


def _nutriente(id_, valor, unidad):
    return {"nutrientId": id_, "value": valor, "unitName": unidad}


# --- USDA -----------------------------------------------------------------


def test_usda_lee_kcal_macros_y_guarda_nombre_en_espanol():
    sesion = _Sesion(
        _Resp(
            {
                "foods": [
                    {
                        "fdcId": 168917,
                        "description": "Quinoa, cooked",
                        "foodNutrients": [
                            _nutriente(1062, 503, "kJ"),  # se ignora: no es kcal
                            _nutriente(1008, 120, "KCAL"),
                            _nutriente(1003, 4.4, "G"),
                            _nutriente(1004, 1.92, "G"),
                            _nutriente(1005, 21.3, "G"),
                        ],
                    }
                ]
            }
        )
    )
    [c] = buscar_en_usda("quinoa cooked", nombre_es="Quinua cocida", session=sesion)
    assert (c.nombre, c.nombre_es) == ("Quinoa, cooked", "Quinua cocida")
    assert (c.kcal_por_100, c.proteina_g_por_100, c.grasa_g_por_100, c.carbo_g_por_100) == (
        120, 4.4, 1.92, 21.3,
    )
    assert c.fuente == "USDA FoodData Central"
    assert c.confianza == "verificado"
    assert "FDC 168917" in c.notas()
    _, url, kw = sesion.llamadas[0]
    assert url == URL_BUSQUEDA
    assert kw["params"]["api_key"] == DEMO_KEY  # sin clave, la de prueba
    assert kw["params"]["query"] == "quinoa cooked"


def test_usda_usa_atwater_si_no_hay_energia_y_descarta_sin_kcal():
    sesion = _Sesion(
        _Resp(
            {
                "foods": [
                    {"fdcId": 1, "description": "Sin energía", "foodNutrients": [_nutriente(1003, 3, "G")]},
                    {
                        "fdcId": 2,
                        "description": "Flour, quinoa",
                        "foodNutrients": [_nutriente(2047, 385, "KCAL"), _nutriente(2048, 378, "KCAL")],
                    },
                ]
            }
        )
    )
    [c] = buscar_en_usda("quinoa flour", api_key="mi-clave", session=sesion)
    assert c.kcal_por_100 == 378  # Atwater específico antes que el general
    assert sesion.llamadas[0][2]["params"]["api_key"] == "mi-clave"


def test_usda_prioriza_alimentos_de_referencia_sobre_platos():
    kcal = [_nutriente(1008, 160, "KCAL")]
    sesion = _Sesion(
        _Resp(
            {
                "foods": [
                    {"fdcId": 1, "description": "Avocado dressing", "dataType": "Survey (FNDDS)", "foodNutrients": kcal},
                    {"fdcId": 2, "description": "Avocado, raw", "dataType": "SR Legacy", "foodNutrients": kcal},
                    {"fdcId": 3, "description": "Avocados, raw, Hass", "dataType": "Foundation", "foodNutrients": kcal},
                ]
            }
        )
    )
    nombres = [c.nombre for c in buscar_en_usda("avocado", session=sesion)]
    assert nombres == ["Avocados, raw, Hass", "Avocado, raw", "Avocado dressing"]


class _SesionSecuencia(_Sesion):
    """Devuelve una respuesta distinta en cada llamada."""

    def __init__(self, *respuestas):
        super().__init__(None)
        self.cola = list(respuestas)

    def _responder(self, metodo, url, **kw):
        self.llamadas.append((metodo, url, kw))
        r = self.cola.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_usda_reintenta_una_vez_los_errores_pasajeros():
    ok = _Resp({"foods": [{"fdcId": 1, "description": "Apple, raw", "foodNutrients": [_nutriente(1008, 52, "KCAL")]}]})
    sesion = _SesionSecuencia(_Resp(status=400), ok)
    assert [c.nombre for c in buscar_en_usda("apple", session=sesion)] == ["Apple, raw"]
    assert len(sesion.llamadas) == 2

    sesion = _SesionSecuencia(requests.ConnectionError("x"), requests.ConnectionError("x"))
    with pytest.raises(BusquedaError, match="no respondió"):
        buscar_en_usda("apple", session=sesion)


def test_usda_no_reintenta_limites_ni_clave_rechazada():
    sesion = _SesionSecuencia(_Resp(status=429))
    with pytest.raises(BusquedaError):
        buscar_en_usda("apple", session=sesion)
    assert len(sesion.llamadas) == 1


def test_usda_limite_de_la_clave_de_prueba_explica_como_seguir():
    with pytest.raises(BusquedaError, match="clave gratuita"):
        buscar_en_usda("apple", session=_Sesion(_Resp(status=429)))


def test_usda_clave_rechazada():
    with pytest.raises(BusquedaError, match="rechazó"):
        buscar_en_usda("apple", api_key="mala", session=_Sesion(_Resp(status=403)))


# --- traducción ----------------------------------------------------------


@pytest.mark.parametrize(
    ("es", "en"),
    [
        ("Arroz blanco cocido", "white rice cooked"),
        ("Pechuga de pollo a la plancha", "chicken breast grilled"),
        ("Palta", "avocado"),
        ("camote sancochado", "sweet potato boiled"),
    ],
)
def test_diccionario(es, en):
    assert traducir_con_diccionario(es) == en


def test_diccionario_no_inventa():
    assert traducir_con_diccionario("Inca Kola") is None


def test_traduccion_con_ia_y_respaldo_si_responde_algo_raro():
    assert traducir_a_ingles("palta", _Modelo({"en": "avocado, raw"})) == "avocado, raw"
    # Con números o basura se ignora la IA y se usa el diccionario.
    assert traducir_a_ingles("palta", _Modelo({"en": "avocado 160 kcal"})) == "avocado"
    assert traducir_a_ingles("palta", _Modelo(RuntimeError("caído"))) == "avocado"


# --- web: verificación de números -----------------------------------------


def test_aparece_acepta_coma_o_punto():
    texto = "Por 100 g: 112 kcal, proteína 2,1 g y grasa 0.3 g."
    assert aparece(112, texto) and aparece(2.1, texto) and aparece(0.3, texto)
    assert not aparece(150, texto)


_FRAGMENTO = {
    "url": "https://www.ejemplo.pe/causa",
    "titulo": "Causa limeña: información nutricional",
    "contenido": "Una porción de 250 g de causa limeña aporta 400 kcal, 10 g de "
    "proteína, 15 g de grasa y 55 g de carbohidratos.",
}


def test_extraer_convierte_la_cantidad_a_100_y_guarda_la_cita():
    modelo = _Modelo(
        {
            "opciones": [
                {
                    "fuente": 1, "nombre": "Causa limeña", "cantidad": 250, "unidad": "g",
                    "kcal": 400, "proteina": 10, "grasa": 15, "carbohidratos": 55,
                    "cita": "Una porción de 250 g de causa limeña aporta 400 kcal",
                }
            ]
        }
    )
    [c] = extraer_valores("causa limeña", [_FRAGMENTO], modelo)
    assert c.kcal_por_100 == pytest.approx(160)
    assert c.proteina_g_por_100 == pytest.approx(4)
    assert c.confianza == "web"
    assert c.fuente == "ejemplo.pe"
    assert "400 kcal" in c.evidencia
    assert c.avisos == []  # 4·4 + 4·22 + 9·6 = 158 ≈ 160


def test_extraer_descarta_lo_que_no_esta_en_la_pagina():
    # kcal inventadas (380 no está en el texto): la opción entera se descarta.
    inventada = _Modelo({"opciones": [{"fuente": 1, "cantidad": 250, "kcal": 380}]})
    assert extraer_valores("causa", [_FRAGMENTO], inventada) == []
    # Cantidad inventada: sin ella no se puede convertir a 100 g.
    sin_cantidad = _Modelo({"opciones": [{"fuente": 1, "cantidad": 300, "kcal": 400}]})
    assert extraer_valores("causa", [_FRAGMENTO], sin_cantidad) == []
    # Una opción inventada no impide aceptar otra correcta del mismo fragmento,
    # pero solo se acepta una por fragmento.
    mezcla = _Modelo(
        {
            "opciones": [
                {"fuente": 1, "cantidad": 250, "kcal": 380},
                {"fuente": 1, "cantidad": 250, "kcal": 400},
                {"fuente": 1, "cantidad": 250, "kcal": 400},
                {"fuente": 9, "cantidad": 250, "kcal": 400},  # fragmento inexistente
            ]
        }
    )
    [c] = extraer_valores("causa", [_FRAGMENTO], mezcla)
    assert c.kcal_por_100 == pytest.approx(160)


def test_extraer_quita_macros_inventados_y_avisa():
    modelo = _Modelo(
        {"opciones": [{"fuente": 1, "cantidad": 250, "kcal": 400, "proteina": 12, "grasa": 15}]}
    )
    [c] = extraer_valores("causa", [_FRAGMENTO], modelo)
    assert c.proteina_g_por_100 is None  # 12 no aparece: desconocido, no 0
    assert c.grasa_g_por_100 == pytest.approx(6)
    assert any("proteína" in a for a in c.avisos)


def test_extraer_sin_cantidad_asume_100_y_avisa_y_detecta_kcal_incoherentes():
    fragmento = dict(_FRAGMENTO, contenido="Chicha morada: 400 kcal, 10 g proteína, 15 g grasa, 55 g carbohidratos.")
    modelo = _Modelo(
        {"opciones": [{"fuente": 1, "kcal": 400, "proteina": 10, "grasa": 15, "carbohidratos": 55}]}
    )
    [c] = extraer_valores("chicha morada", [fragmento], modelo)
    assert c.kcal_por_100 == 400
    textos = " ".join(c.avisos)
    assert "100 g" in textos  # cantidad asumida
    assert "no cuadran" not in textos  # 40 + 220 + 135 = 395 ≈ 400


def test_extraer_avisa_si_las_kcal_no_cuadran():
    fragmento = dict(_FRAGMENTO, contenido="Por 100 g: 900 kcal, 10 g proteína, 1 g grasa, 5 g carbohidratos.")
    modelo = _Modelo(
        {"opciones": [{"fuente": 1, "cantidad": 100, "kcal": 900, "proteina": 10, "grasa": 1, "carbohidratos": 5}]}
    )
    [c] = extraer_valores("x", [fragmento], modelo)
    assert any("no cuadran" in a for a in c.avisos)


def test_extraer_modelo_que_no_responde_json():
    with pytest.raises(BusquedaError):
        extraer_valores("x", [_FRAGMENTO], _Modelo("esto no es json"))


# --- web: Tavily --------------------------------------------------------


def test_tavily_envia_la_clave_y_devuelve_fragmentos():
    sesion = _Sesion(
        _Resp({"results": [{"title": "T", "url": "https://a.pe", "content": "texto"}, {"url": "", "content": "x"}]})
    )
    res = consultar_tavily("causa limeña", "tvly-123", session=sesion)
    assert res == [{"url": "https://a.pe", "titulo": "T", "contenido": "texto"}]
    metodo, url, kw = sesion.llamadas[0]
    assert (metodo, url) == ("POST", URL_TAVILY)
    assert kw["headers"]["Authorization"] == "Bearer tvly-123"
    assert "causa limeña" in kw["json"]["query"]
    assert kw["json"]["search_depth"] == "basic"  # 1 crédito


@pytest.mark.parametrize(("estado", "texto"), [(401, "rechazó"), (432, "gratuitas"), (429, "espera")])
def test_tavily_errores_legibles(estado, texto):
    with pytest.raises(BusquedaError, match=texto):
        consultar_tavily("x", "k", session=_Sesion(_Resp(status=estado)))


def test_web_sin_clave_o_sin_ia():
    with pytest.raises(BusquedaError, match="Tavily"):
        buscar_en_web("x", api_key=None, proveedor=_Modelo())
    with pytest.raises(BusquedaError, match="proveedor de IA"):
        buscar_en_web("x", api_key="k", proveedor=None)


# --- agregador -----------------------------------------------------------


def _buscador(**kw):
    base = dict(
        off=lambda t: [_cand("OFF 1"), _cand("OFF 2")],
        usda=lambda en, **k: [_cand("USDA 1", "USDA"), _cand("USDA 2", "USDA")],
        web=lambda t, **k: [_cand("Web 1", "ejemplo.pe")],
        traducir=lambda t, p: "translated",
    )
    base.update(kw)
    return BuscadorAlimentos(**base)


def test_agregador_intercala_genericos_y_productos():
    res = _buscador().buscar("arroz")
    assert [c.nombre for c in res.candidatos] == ["USDA 1", "OFF 1", "USDA 2", "OFF 2"]
    assert res.avisos == [] and res.web_usada is False


def test_agregador_una_fuente_caida_no_tumba_las_demas():
    def off(t):
        raise BusquedaError("Open Food Facts no responde.")

    res = _buscador(off=off).buscar("arroz")
    assert [c.fuente for c in res.candidatos] == ["USDA", "USDA"]
    assert res.avisos == ["Open Food Facts no responde."]


def test_agregador_todas_caidas_lanza_error():
    def falla(*a, **k):
        raise BusquedaError("caída")

    with pytest.raises(BusquedaError):
        _buscador(off=falla, usda=falla).buscar("arroz")


def test_agregador_sin_traduccion_omite_usda_con_aviso():
    res = _buscador(traducir=lambda t, p: None).buscar("inca kola")
    assert [c.fuente for c in res.candidatos] == ["Open Food Facts", "Open Food Facts"]
    assert "USDA se omitió" in res.avisos[0]


def test_agregador_usa_consulta_en_del_modelo():
    vistos = []
    _buscador(usda=lambda en, **k: vistos.append(en) or []).buscar("palta", consulta_en="avocado")
    assert vistos == ["avocado"]


def test_agregador_web_solo_si_se_pide_y_hay_clave_e_ia():
    claves = {"tavily": "tvly-1"}
    buscador = _buscador(proveedor=_Modelo(), clave=claves.get)
    assert buscador.web_disponible() is True
    assert buscador.buscar("causa").web_usada is False  # no se pidió
    res = buscador.buscar("causa", web=True)
    assert res.web_usada is True
    assert res.candidatos[0].nombre == "Web 1"  # lo pedido, primero

    sin_clave = _buscador(proveedor=_Modelo()).buscar("causa", web=True)
    assert sin_clave.web_usada is False
    assert "Tavily" in " ".join(sin_clave.avisos)


def test_agregador_web_reutiliza_la_busqueda_anterior():
    llamadas = []
    buscador = _buscador(
        proveedor=_Modelo(),
        clave={"tavily": "k"}.get,
        off=lambda t: llamadas.append("off") or [_cand("OFF 1")],
        usda=lambda en, **k: llamadas.append("usda") or [_cand("USDA 1", "USDA")],
        web=lambda t, **k: llamadas.append("web") or [_cand("Web 1", "ejemplo.pe")],
    )
    buscador.buscar("causa")
    res = buscador.buscar("causa", web=True)
    assert sorted(llamadas) == ["off", "usda", "web"]  # USDA y OFF una sola vez
    assert [c.nombre for c in res.candidatos] == ["Web 1", "USDA 1", "OFF 1"]


def test_agregador_respeta_fuentes_desactivadas():
    opciones = OpcionesBusqueda(open_food_facts=False, usda=True, web=False)
    res = _buscador(opciones=lambda: opciones).buscar("arroz")
    assert {c.fuente for c in res.candidatos} == {"USDA"}
    with pytest.raises(BusquedaError, match="al menos una fuente"):
        _buscador(opciones=lambda: OpcionesBusqueda(False, False, False)).buscar("x")


def test_agregador_guarda_en_cache_las_busquedas_sin_errores():
    llamadas = []
    buscador = _buscador(off=lambda t: llamadas.append(t) or [_cand("OFF")])
    buscador.buscar("arroz")
    buscador.buscar("ARROZ")
    assert llamadas == ["arroz"]


# --- credenciales y API de escritorio ------------------------------------


class _LlaveroFalso:
    def __init__(self):
        self.datos = {}

    def get_password(self, servicio, usuario):
        return self.datos.get((servicio, usuario))

    def set_password(self, servicio, usuario, valor):
        self.datos[(servicio, usuario)] = valor

    def delete_password(self, servicio, usuario):
        self.datos.pop((servicio, usuario), None)


@pytest.fixture
def llavero(monkeypatch):
    falso = _LlaveroFalso()
    monkeypatch.setattr("app.security.credentials._keyring", lambda: falso)
    return falso


def test_claves_de_busqueda_no_usan_la_clave_de_ia(monkeypatch, llavero):
    from app.security.credentials import leer_api_key

    monkeypatch.setenv("NUTRICIONAGENT_API_KEY", "clave-de-la-ia")
    assert leer_api_key("tavily") is None
    assert leer_api_key("usda") is None
    monkeypatch.setenv("NUTRICIONAGENT_API_KEY_TAVILY", "tvly-entorno")
    assert leer_api_key("tavily") == "tvly-entorno"


@pytest.fixture
def api(tmp_path: Path, llavero):
    from app.bootstrap import construir_contexto
    from app.config import AISettings, OllamaSettings, OpenAICompatSettings, Settings
    from app.desktop_api import DesktopApi

    data = tmp_path / "data" / "vault"
    data.mkdir(parents=True)
    ollama = OllamaSettings()
    ctx = construir_contexto(
        Settings(
            project_root=tmp_path,
            data_dir=data,
            log_level="WARNING",
            ollama=ollama,
            ai=AISettings(proveedor="ninguno", ollama=ollama, openai=OpenAICompatSettings()),
        )
    )
    yield DesktopApi(ctx)
    ctx.cerrar()


def _ok(respuesta):
    assert respuesta["ok"] is True, respuesta
    return respuesta.get("data")


def test_api_opciones_y_claves_de_busqueda(api, llavero):
    estado = _ok(api.estado_busqueda())
    assert estado["opciones"] == {"open_food_facts": True, "usda": True, "web": True}
    assert estado["tavily_clave"] is False and estado["web_disponible"] is False

    _ok(api.guardar_clave_busqueda("tavily", "tvly-abc"))
    assert ("NutricionAgent", "api_key:tavily") in llavero.datos
    estado = _ok(api.estado_busqueda())
    assert estado["tavily_clave"] is True
    # Con clave pero sin proveedor de IA («ninguno») la web sigue sin estar disponible.
    assert estado["web_disponible"] is False
    assert "proveedor de IA" in estado["motivo_web"]

    _ok(api.borrar_clave_busqueda("tavily"))
    assert _ok(api.estado_busqueda())["tavily_clave"] is False
    assert api.guardar_clave_busqueda("google", "x")["ok"] is False


def test_api_guardar_ajustes_conserva_las_opciones_de_busqueda(api):
    _ok(api.guardar_ajustes_busqueda({"open_food_facts": True, "usda": False, "web": False}))
    # Otras vistas guardan ajustes sin el campo «busqueda»: no debe perderse.
    actuales = _ok(api.ajustes())
    actuales.pop("busqueda", None)
    _ok(api.guardar_ajustes({k: v for k, v in actuales.items() if k in ("proveedor", "tema")}))
    assert _ok(api.estado_busqueda())["opciones"]["usda"] is False
