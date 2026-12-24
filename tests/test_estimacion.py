"""Estimación de comidas: motor, guardado, fotos y contrato con la interfaz."""

from __future__ import annotations

import base64
import json
import statistics
from datetime import date

import pytest

from app.agent.operations import EstimarComidaOp, validar_operacion
from app.core.nutrition import calcular_receta, calcular_totales_dia
from app.core.results import Fuente
from app.estimation.fotos import (
    MAX_BYTES,
    FotoNoValida,
    identificar_plato,
    interpretar_etiqueta,
    leer_etiqueta,
    leer_imagen,
)
from app.estimation.motor import IngredienteMencionado, calcular, estimar
from app.estimation.porciones import buscar_comun
from app.models.domain import Alimento, IngredienteReceta, Receta
from app.providers.base import Imagen, ProveedorError, modelo_con_vision
from app.providers.openai_compat import _contenido
from app.services.agent_service import AgentService
from app.storage.vault import Vault
from tests.test_desktop_api import _ok, api  # noqa: F401
from tools.eval import evaluar

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
FOTO = "data:image/png;base64," + base64.b64encode(PNG).decode()
POLLO_CON_ARROZ = [
    {"nombre": "arroz blanco", "en": "white rice", "estado": "cocido"},
    {"nombre": "pollo", "en": "chicken", "estado": "cocido"},
    {"nombre": "ensalada de lechuga y tomate", "en": "salad", "estado": "crudo"},
]


class IA:
    model = "gemini-flash-lite-latest"
    es_local = False
    admite_url_context = False

    def __init__(self, respuesta, vision=True):
        self.respuesta, self.admite_imagenes = respuesta, vision
        self.imagenes, self.llamadas = [], 0

    def generate(self, prompt, imagenes=(), **_):
        self.llamadas += 1
        self.imagenes += imagenes
        return json.dumps(self.respuesta)


def _m(nombre, **kw):
    return IngredienteMencionado(nombre=nombre, **kw)


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path / "data", tmp_path / "backups", root_for_backup=tmp_path)


# --- motor ---
def test_plato_sin_cantidades_da_rango_supuestos_y_una_sola_pregunta():
    e = estimar("Arroz con pollo y ensalada", [IngredienteMencionado(**i) for i in POLLO_CON_ARROZ], [])
    bajo, alto = e.rango["kcal"]
    assert bajo < e.total["kcal"] < alto
    assert e.confianza == "baja" and e.motivos
    assert all(i.supuesta and i.medida for i in e.ingredientes)
    # Pregunta por lo que más ensancha el rango, con opciones en gramos.
    anchos = [i.maximo - i.minimo for i in e.ingredientes]
    assert e.pregunta is not None and anchos[e.pregunta.indice] > 0
    assert e.pregunta.indice != 2  # la ensalada apenas pesa en las kcal
    assert all(o["gramos"] > 0 for o in e.pregunta.opciones)


def test_el_rango_es_la_suma_de_minimos_y_maximos():
    e = estimar("x", [_m("arroz blanco", estado="cocido"), _m("aceite vegetal")], [])
    por_g = [i.kcal / i.cantidad for i in e.ingredientes]
    assert e.rango["kcal"][0] == pytest.approx(sum(k * i.minimo for k, i in zip(por_g, e.ingredientes)), abs=1)
    assert e.rango["kcal"][1] == pytest.approx(sum(k * i.maximo for k, i in zip(por_g, e.ingredientes)), abs=1)


def test_cantidades_en_gramos_no_dejan_rango_ni_pregunta():
    e = estimar("x", [_m("arroz blanco", estado="cocido", cantidad=150, medida="g")], [])
    assert e.rango["kcal"][0] == e.rango["kcal"][1]
    assert e.confianza == "alta" and e.pregunta is None


def test_crudo_y_cocido_son_alimentos_distintos():
    crudo, cocido = buscar_comun("arroz blanco", "crudo"), buscar_comun("arroz blanco", "cocido")
    assert crudo.fdc_id != cocido.fdc_id
    assert crudo.por_100["kcal"] > 2 * cocido.por_100["kcal"]


def test_alimento_propio_tiene_prioridad():
    mio = Alimento(id="arroz_blanco_cocido", nombre="Arroz blanco cocido", kcal_por_100=140)
    e = estimar("x", [_m("arroz blanco", estado="cocido", cantidad=100, medida="g")], [mio])
    assert e.ingredientes[0].clave == "tuyo:arroz_blanco_cocido"
    assert e.total["kcal"] == pytest.approx(140)


def test_ingrediente_sin_datos_es_al_menos_y_no_cero():
    e = estimar("x", [_m("arroz blanco", estado="cocido"), _m("zzz inventado")], [])
    assert e.total.get("kcal") is None
    assert e.al_menos["kcal"] > 0
    assert e.confianza == "baja"
    assert "Sin datos" in e.ingredientes[1].aviso


def test_el_peso_total_se_reparte():
    e = estimar("x", [_m("arroz blanco", estado="cocido"), _m("frejoles", estado="cocido")], [], total_g=300)
    assert sum(i.cantidad for i in e.ingredientes) == pytest.approx(300, abs=1)


def test_el_peso_total_limita_aunque_falte_un_ingrediente():
    mencionados = [_m("arroz blanco", estado="cocido"), _m("pollo", estado="cocido"), _m("zzz inventado")]
    e = estimar("x", mencionados, [], total_g=200)
    assert sum(i.cantidad or 0 for i in e.ingredientes) == pytest.approx(200, abs=1)
    # Si lo conocido cabe de sobra, el resto es de lo que falta: no se estira.
    e = estimar("x", mencionados, [], total_g=5000)
    assert sum(i.cantidad or 0 for i in e.ingredientes) < 1000


def test_recalcular_no_usa_ia_y_respeta_lo_editado():
    e = estimar("x", [_m("arroz blanco", estado="cocido"), _m("pollo", estado="cocido")], [])
    editado = e.ingredientes[0].model_copy(
        update=dict(cantidad=200, minimo=200, maximo=200, exacta=True, supuesta=False, medida=None)
    )
    nuevo = calcular("x", [editado, e.ingredientes[1]], [])
    assert nuevo.ingredientes[0].cantidad == 200
    assert nuevo.pregunta.indice == 1


# --- operación y servicio ---
def test_la_operacion_ignora_calorias_inventadas_por_la_ia():
    op = validar_operacion(
        {"tipo": "estimar_comida", "plato": "x", "ingredientes": [{"nombre": "arroz", "kcal": 9999}]}
    )
    assert isinstance(op, EstimarComidaOp)
    assert not hasattr(op.ingredientes[0], "kcal")


def test_cantidades_que_el_usuario_no_dijo_se_descartan(vault):
    ia = IA(
        {
            "tipo": "estimar_comida",
            "plato": "Arroz con pollo",
            "total_g": 450,
            "ingredientes": [
                {"nombre": "arroz blanco", "estado": "cocido", "cantidad": 180, "medida": "g"},
                {"nombre": "pollo", "estado": "cocido", "cantidad": 120, "medida": "g"},
            ],
        }
    )
    s = AgentService(vault, ia)
    op = s.responder("comí arroz con 120 g de pollo").operacion
    assert op.total_g is None
    assert op.ingredientes[0].cantidad is None
    assert op.ingredientes[1].cantidad == 120
    assert ia.llamadas == 1


def _servicio(vault):
    s = AgentService(vault, IA({}))
    r = s.ejecutar(
        validar_operacion({"tipo": "estimar_comida", "plato": "Arroz con pollo", "ingredientes": POLLO_CON_ARROZ}),
        s.registro(),
    )
    return s, r


def test_estimar_no_guarda_nada(vault):
    s, r = _servicio(vault)
    assert r.datos["estimacion"]["total"]["kcal"] > 0
    assert not r.cambio
    assert vault.read_recetas() == [] and vault.read_alimentos() == []
    assert s.registro().items == []


def test_guardar_crea_receta_estimada_y_registra(vault):
    s, r = _servicio(vault)
    e = estimar("Arroz con pollo", [IngredienteMencionado(**i) for i in POLLO_CON_ARROZ], [])
    s.guardar_estimacion(e.plato, e.ingredientes, registrar=True, etiqueta="almuerzo")
    receta = vault.read_recetas()[0]
    assert receta.origen == "estimacion" and receta.confianza == "baja"
    assert receta.ingredientes[0].cantidad_min < receta.ingredientes[0].cantidad_max
    alimentos = {a.id: a for a in vault.read_alimentos()}
    assert len(alimentos) == 3 and all("USDA" in (a.fuente or "") for a in alimentos.values())
    assert calcular_receta(receta, vault).fuente is Fuente.ESTIMADO
    totales = calcular_totales_dia(s.registro(), vault)
    assert totales.total.kcal == pytest.approx(e.total["kcal"], rel=0.01)
    # Repetir el plato reutiliza los alimentos y no pisa la receta anterior.
    s.guardar_estimacion(e.plato, e.ingredientes, registrar=False)
    assert len(vault.read_alimentos()) == 3
    assert len({x.id for x in vault.read_recetas()}) == 2


# --- compatibilidad de la bóveda ---
def test_receta_normal_se_escribe_igual_y_la_estimada_deja_copia(vault, tmp_path):
    vault.write_alimentos([Alimento(id="arroz", nombre="Arroz", kcal_por_100=130)])
    normal = Receta(id="a", nombre="A", ingredientes=[IngredienteReceta(alimento_id="arroz", cantidad=100)])
    vault.write_recetas([normal])
    antes = vault.recetas_path.read_text(encoding="utf-8")
    assert not any(c in antes for c in ("origen", "confianza", "cantidad_min"))
    copia = tmp_path / "backups" / "antes-de-estimaciones" / vault.recetas_path.name
    assert not copia.exists()
    estimada = normal.model_copy(update={"id": "b", "origen": "estimacion", "confianza": "media"})
    vault.write_recetas([normal, estimada])
    assert copia.read_text(encoding="utf-8") == antes
    vault.write_recetas([normal, estimada, estimada.model_copy(update={"id": "c"})])
    assert copia.read_text(encoding="utf-8") == antes
    assert vault.read_recetas()[1].origen == "estimacion"


# --- fotos ---
@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://example.com/a.png",
        "data:text/html;base64,PGI+",
        "data:image/png;base64," + base64.b64encode(b"<html>").decode(),
        "data:image/png;base64,abc",
        "data:image/png;base64," + "A" * (MAX_BYTES * 2),
    ],
    ids=["vacia", "enlace", "html", "html-disfrazado", "base64-roto", "enorme"],
)
def test_foto_no_valida(url):
    with pytest.raises(FotoNoValida):
        leer_imagen(url)


def test_el_tipo_sale_del_contenido():
    assert leer_imagen(FOTO.replace("image/png", "image/jpeg")).tipo == "image/png"


def test_etiqueta_convierte_unidades_y_no_inventa():
    e = interpretar_etiqueta({"kj": 565, "proteina_g": 2.1, "sal_g": 0.3, "cantidad_referencia": 30})
    assert e.valores["kcal"] == pytest.approx(135, abs=0.1)
    assert e.valores["sodio_mg"] == pytest.approx(120)
    assert "grasa_g" not in e.valores and "potasio_mg" not in e.valores
    assert len(e.avisos) == 2


def test_etiqueta_avisa_si_no_cuadra_o_falta_la_cantidad():
    e = interpretar_etiqueta({"kcal": 50, "proteina_g": 10, "grasa_g": 20, "carbo_g": 60})
    assert any("no cuadran" in a for a in e.avisos)
    assert any("cantidad" in a for a in e.avisos)


def test_foto_de_plato_nunca_trae_cantidades():
    ia = IA({"plato": "Lomo saltado", "ingredientes": [{"nombre": "arroz", "cantidad": 300, "medida": "g"}, "x"]})
    plato, ingredientes = identificar_plato(FOTO, ia)
    assert plato == "Lomo saltado" and len(ingredientes) == 1
    assert ingredientes[0].cantidad is None and ingredientes[0].medida is None
    assert ia.imagenes[0].datos == PNG


def test_modelo_sin_vision_no_recibe_la_foto():
    ia = IA({"kcal": 1}, vision=False)
    with pytest.raises(ProveedorError):
        leer_etiqueta(FOTO, ia)
    assert ia.llamadas == 0


def test_formato_de_imagen_openai_y_deteccion_de_vision():
    assert _contenido("hola", ()) == "hola"
    partes = _contenido("hola", [Imagen("image/png", PNG)])
    assert partes[1]["image_url"]["url"] == FOTO
    assert modelo_con_vision("models/gemini-flash-lite-latest")
    assert not modelo_con_vision("qwen3:4b-instruct")


# --- API de escritorio ---
def test_api_estimacion_completa(api):  # noqa: F811
    e = estimar("Arroz con pollo", [IngredienteMencionado(**i) for i in POLLO_CON_ARROZ], []).model_dump(mode="json")
    e2 = _ok(api.recalcular_estimacion(e["plato"], e["ingredientes"][:2]))
    assert len(e2["ingredientes"]) == 2
    r = _ok(api.guardar_estimacion(e2["plato"], e2["ingredientes"], True, date.today().isoformat(), None))
    assert r["resultado"]["datos"]["receta"]["origen"] == "estimacion"
    # Editar la receta desde Recetas no pierde que es estimada.
    receta = r["resultado"]["datos"]["receta"]
    for campo in ("origen", "confianza"):
        receta.pop(campo)
    receta["nombre"] = "Otro nombre"
    assert _ok(api.guardar_receta(receta))["origen"] == "estimacion"


def test_api_rechaza_datos_invalidos(api):  # noqa: F811
    assert api.recalcular_estimacion("x", "no es una lista")["ok"] is False
    assert api.leer_etiqueta("no es una foto")["ok"] is False
    assert not api.estado()["data"]["proveedor"].get("admite_fotos")


# --- precisión frente a USDA (respuestas grabadas) ---
def test_error_frente_a_referencias_no_empeora():
    """Objetivo fijado tras la primera medición: ver docs/EVALUACION.md."""
    grabadas = json.loads((evaluar.GRABACIONES / "estimacion.json").read_text(encoding="utf-8"))["respuestas"]
    filas = evaluar.evaluar_estimacion(evaluar.Grabado(grabadas), evaluar.cargar("estimacion"))
    assert not [f["id"] for f in filas if f["fallo"]]
    con_peso = [f for f in filas if f["categoria"] == "con peso"]
    assert statistics.median(abs(f["error_kcal"]) for f in con_peso) <= 0.20
    assert sum(f["dentro_del_rango"] for f in con_peso) >= 0.8 * len(con_peso)


def test_el_banco_no_usa_platos_que_estan_en_la_tabla():
    from app.estimation.porciones import por_fdc

    for c in evaluar.cargar("estimacion"):
        fdc = int(c["referencia"]["fuente"].split("FDC ")[1].split(":")[0])
        assert por_fdc(fdc) is None, c["id"]
