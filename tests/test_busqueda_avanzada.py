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


# Texto que el lector sin IA no entiende (no dice «kcal» ni «calorías»):
# solo la IA puede leerlo, y sus números se siguen verificando contra el texto.
_LIBRE = {
    "url": "https://www.recetas.pe/causa",
    "titulo": "Causa limeña casera",
    "contenido": "Según la receta, una porción de causa limeña (250 g) ronda 400 de "
    "energía, con 10 gramos de proteína, 15 de grasa y 55 de carbohidratos.",
}


def _opcion_ia(**kw):
    base = {"fuente": 1, "nombre": "Causa limeña", "cantidad": 250, "unidad": "g", "kcal": 400}
    base.update(kw)
    return {"opciones": [base]}


def test_lector_sin_ia_lee_el_fragmento_y_no_llama_al_modelo():
    modelo = _Modelo()  # sin respuestas: fallaría si se le llamara
    [c] = extraer_valores("causa limeña", [_FRAGMENTO], modelo)
    assert modelo.prompts == []
    assert c.kcal_por_100 == pytest.approx(160)  # 400 kcal / 250 g
    assert c.proteina_g_por_100 == pytest.approx(4)
    assert c.grasa_g_por_100 == pytest.approx(6)
    assert c.carbo_g_por_100 == pytest.approx(22)
    assert c.confianza == "web" and c.fuente == "ejemplo.pe"
    assert "400 kcal" in c.evidencia
    assert c.avisos == []  # 4·4 + 4·22 + 9·6 = 158 ≈ 160


def test_lector_sin_ia_funciona_sin_proveedor():
    [c] = extraer_valores("causa limeña", [_FRAGMENTO], None)
    assert c.kcal_por_100 == pytest.approx(160)


def test_lector_ignora_paginas_que_no_hablan_del_alimento():
    otro = dict(_FRAGMENTO, titulo="Ceviche", contenido="El ceviche aporta 150 kcal por 100 g.")
    assert extraer_valores("causa limeña", [otro], None) == []


def test_ia_solo_recibe_lo_que_el_lector_no_entendio():
    modelo = _Modelo(_opcion_ia(fuente=2, proteina=10, grasa=15, carbohidratos=55))
    res = extraer_valores("causa limeña", [_FRAGMENTO, _LIBRE], modelo)
    assert [c.fuente for c in res] == ["ejemplo.pe", "recetas.pe"]
    assert "[2]" in modelo.prompts[0] and "[1]" not in modelo.prompts[0]
    assert res[1].kcal_por_100 == pytest.approx(160)


def test_ia_descarta_lo_que_no_esta_en_la_pagina():
    # kcal inventadas (380 no está en el texto): la opción entera se descarta.
    assert extraer_valores("causa", [_LIBRE], _Modelo(_opcion_ia(kcal=380))) == []
    # Cantidad inventada: sin ella no se puede convertir a 100 g.
    assert extraer_valores("causa", [_LIBRE], _Modelo(_opcion_ia(cantidad=300))) == []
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
    [c] = extraer_valores("causa", [_LIBRE], mezcla)
    assert c.kcal_por_100 == pytest.approx(160)


def test_ia_quita_macros_inventados_y_avisa():
    [c] = extraer_valores("causa", [_LIBRE], _Modelo(_opcion_ia(proteina=12, grasa=15)))
    assert c.proteina_g_por_100 is None  # 12 no aparece: desconocido, no 0
    assert c.grasa_g_por_100 == pytest.approx(6)
    assert any("proteína" in a for a in c.avisos)


def test_ia_de_razonamiento_con_texto_antes_del_json():
    # Lo que hacía el modelo del usuario: razona en texto y luego da el JSON.
    crudo = (
        "The user wants me to extract nutritional values... Option {fuente: 1}.\n"
        "<think>pensando…</think>\n```json\n" + json.dumps(_opcion_ia()) + "\n```"
    )
    [c] = extraer_valores("causa", [_LIBRE], _Modelo(crudo))
    assert c.kcal_por_100 == pytest.approx(160)


def test_ia_sin_json_explica_el_problema():
    # Respuesta cortada por el límite de tokens, sin JSON (el fallo reportado).
    cortada = "The user wants me to extract nutritional values for causa. Option from fragment 2: fuente: 2"
    with pytest.raises(BusquedaError, match="razonamiento"):
        extraer_valores("causa", [_LIBRE], _Modelo(cortada))


def test_si_la_ia_falla_se_muestra_lo_del_lector_con_aviso():
    res = extraer_valores("causa limeña", [_FRAGMENTO, _LIBRE], _Modelo("sin json"))
    assert [c.fuente for c in res] == ["ejemplo.pe"]
    assert "sin IA" in res.avisos[0]


def test_ia_pide_respuesta_corta_y_mas_tokens():
    class _Espia(_Modelo):
        def generate(self, prompt, **kw):
            self.kw = kw
            return super().generate(prompt, **kw)

    modelo = _Espia(_opcion_ia())
    extraer_valores("causa", [_LIBRE], modelo)
    assert modelo.kw["options"]["num_predict"] >= 4096
    assert "No expliques tu razonamiento" in modelo.prompts[0]


def test_sin_cantidad_asume_100_y_avisa():
    fragmento = dict(_FRAGMENTO, contenido="Chicha morada: 400 kcal, 10 g proteína, 15 g grasa, 55 g carbohidratos.")
    [c] = extraer_valores("chicha morada", [fragmento], None)
    assert c.kcal_por_100 == 400
    textos = " ".join(c.avisos)
    assert "100 g" in textos  # cantidad asumida
    assert "no cuadran" not in textos  # 40 + 220 + 135 = 395 ≈ 400


def test_avisa_si_las_kcal_no_cuadran():
    fragmento = dict(_FRAGMENTO, contenido="Por 100 g de causa: 900 kcal, 10 g proteína, 1 g grasa, 5 g carbohidratos.")
    [c] = extraer_valores("causa", [fragmento], None)
    assert any("no cuadran" in a for a in c.avisos)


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


def test_web_sin_clave_no_busca():
    with pytest.raises(BusquedaError, match="Tavily"):
        buscar_en_web("x", api_key=None, proveedor=_Modelo())


def test_web_sin_ia_funciona_con_el_lector():
    sesion = _Sesion(
        _Resp(
            {
                "results": [
                    {
                        "title": "Causa Limeña",
                        "url": "https://nutriscan.app/es/causa-limena",
                        # Formato real devuelto por Tavily en la prueba con el usuario.
                        "content": "Causa Limeña: 350 calories, 40 g carbs, 18 g protein "
                        "and 12 g fat per 1 Serving (~200g).",
                    }
                ]
            }
        )
    )
    [c] = buscar_en_web("causa limeña", api_key="k", proveedor=None, session=sesion)
    assert c.kcal_por_100 == pytest.approx(175)  # 350 kcal / 200 g
    assert c.proteina_g_por_100 == pytest.approx(9)
    assert c.carbo_g_por_100 == pytest.approx(20)
    assert c.grasa_g_por_100 == pytest.approx(6)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Causa Limeña: 350 calories, 40 g carbs, 18 g protein and 12 g fat per 1 Serving (~200g).",
         (350, 200, "g", 18, 12, 40)),
        ("Por cada 100 g: 165 kcal; proteínas 4,2 g; grasas 6,1 g; carbohidratos 23 g.",
         (165, 100, "g", 4.2, 6.1, 23)),
        ("Por 100 g. Calorías: 120 · Proteína: 4,4 g · Grasa total: 1,9 g · Grasas saturadas: 0,2 g · Carbohidratos: 21,3 g",
         (120, 100, "g", 4.4, 1.9, 21.3)),
        # Etiqueta antes del valor: el «2 g» es de la proteína, no «2 g Total Fat».
        ("Energy (kcal) 160 Protein 2 g Total Fat 14.7g Carbohydrates 8.5 g per 100g",
         (160, 100, "g", 2, 14.7, 8.5)),
        ("La chicha morada tiene 46 kcal por 100 ml y 11 g de carbohidratos.",
         (46, 100, "ml", None, None, 11)),
        ("Energía 1540 kJ / 368 kcal por 100 g", (368, 100, "g", None, None, None)),
    ],
)
def test_lector_formatos_habituales(texto, esperado):
    from app.search.lector import leer_valores

    o = leer_valores("x", texto)
    assert (o["kcal"], o["cantidad"], o["unidad"], o["proteina"], o["grasa"], o["carbohidratos"]) == esperado


def test_web_quita_duplicados_del_mismo_sitio_e_invisibles():
    contenido = "Causa Limeña: 350​ calories, 40 g carbs, 18 g protein and 12 g fat per 1 Serving (~200g)."
    sesion = _Sesion(
        _Resp(
            {
                "results": [
                    {"title": "Causa", "url": "https://nutriscan.app/es/causa", "content": contenido},
                    {"title": "Causa", "url": "https://nutriscan.app/en/causa", "content": contenido},
                ]
            }
        )
    )
    res = buscar_en_web("causa limeña", api_key="k", proveedor=None, session=sesion)
    assert len(res) == 1
    assert "​" not in res[0].evidencia


def test_lector_cita_corta_sin_menus_de_la_pagina():
    from app.search.lector import leer_valores

    menu = "Deutsch Français Italiano Русский Svenska Polski Português " * 4
    o = leer_valores("causa", menu + "Causa Limeña: 350 calories, 40 g carbs, 18 g protein and 12 g fat.")
    assert "350 calories" in o["cita"]
    assert len(o["cita"]) < 280
    assert o["cita"].count("Deutsch") <= 1  # no arrastra el menú entero


def test_lector_sin_kcal_no_devuelve_nada():
    from app.search.lector import leer_valores

    assert leer_valores("causa", "Tiempo de preparación 40 minutos. Rinde 6 porciones.") is None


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
    buscador = _buscador(proveedor=None, clave=claves.get)  # sin IA también vale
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


def test_agregador_muestra_los_avisos_de_la_web():
    from app.search.web import ListaWeb

    def web(t, **k):
        lista = ListaWeb([_cand("Web 1", "ejemplo.pe")])
        lista.avisos = ["La IA no pudo leer algunas páginas."]
        return lista

    res = _buscador(clave={"tavily": "k"}.get, web=web).buscar("causa", web=True)
    assert "La IA no pudo leer algunas páginas." in res.avisos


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

    monkeypatch.setenv("NUTRITIONAGENT_API_KEY", "clave-de-la-ia")
    assert leer_api_key("tavily") is None
    assert leer_api_key("usda") is None
    monkeypatch.setenv("NUTRITIONAGENT_API_KEY_TAVILY", "tvly-entorno")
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
    assert estado["opciones"] == {"open_food_facts": True, "usda": True, "web": True, "literatura": True}
    assert estado["tavily_clave"] is False and estado["web_disponible"] is False

    _ok(api.guardar_clave_busqueda("tavily", "tvly-abc"))
    assert ("NutritionAgent", "api_key:tavily") in llavero.datos
    estado = _ok(api.estado_busqueda())
    assert estado["tavily_clave"] is True
    # Sin proveedor de IA («ninguno») la web funciona igual con el lector sin IA.
    assert estado["web_disponible"] is True
    assert estado["web_con_ia"] is False
    assert estado["motivo_web"] is None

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


def test_con_la_web_como_unica_fuente_se_busca_en_ella_sin_pedirlo():
    res = _buscador(
        opciones=lambda: OpcionesBusqueda(open_food_facts=False, usda=False, web=True),
        clave=lambda s: "tvly-1" if s == "tavily" else None,
    ).buscar("causa")
    assert res.web_usada is True
    assert [c.nombre for c in res.candidatos] == ["Web 1"]


def test_tavily_profundo_trae_el_texto_completo():
    sesion = _Sesion(
        _Resp({"results": [{"title": "T", "url": "https://a.pe", "content": "trozo", "raw_content": "página entera"}]})
    )
    [r] = consultar_tavily("quinua", "tvly-1", profundo=True, session=sesion)
    assert r["texto"] == "página entera"
    cuerpo = sesion.llamadas[0][2]["json"]
    assert cuerpo["search_depth"] == "advanced" and cuerpo["include_raw_content"] == "markdown"
