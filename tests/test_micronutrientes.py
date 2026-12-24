"""Nutrientes adicionales: unidades, totales, bóveda, fuentes y completado."""

from __future__ import annotations

from datetime import date

import pytest
import requests

from app.agent.operations import validar_operacion
from app.core.cobertura import describir
from app.core.nutrition import calcular_receta, calcular_totales_dia
from app.core.reports import generar_reporte_diario, generar_reporte_semanal
from app.core.results import Cobertura, Fuente
from app.models.domain import Alimento, IngredienteReceta, ItemComida, Receta, RegistroDiario
from app.models.nutrientes import CAMPOS_EXTRA_POR_100, g_a_mg, sal_g_a_sodio_mg
from app.search import BuscadorAlimentos
from app.search.agregador import OpcionesBusqueda
from app.search.base import BusquedaError, CandidatoAlimento
from app.search.openfoodfacts import (
    URL_CODIGO,
    _candidato,
    buscar_por_codigo,
    es_codigo_barras,
)
from app.search.usda import _candidato as _candidato_usda
from app.services.agent_service import AgentService
from app.services.completar import aplicar, proponer
from app.storage.vault import Vault
from tests.test_desktop_api import _ok, api  # noqa: F401
from tests.test_openfoodfacts import _Resp, _Sesion

DIA = date(2026, 12, 20)
MACROS = dict(kcal_por_100=100, proteina_g_por_100=10, grasa_g_por_100=5, carbo_g_por_100=8)
CODIGO = "3017620422003"


@pytest.fixture
def vault(tmp_path):
    return Vault(tmp_path / "data", tmp_path / "backups", root_for_backup=tmp_path)


def _alimento(id_, **extra):
    return Alimento(id=id_, nombre=id_.title(), **{**MACROS, **extra})


def _dia(*items, fecha=DIA):
    return RegistroDiario(fecha=fecha, items=[ItemComida(**i) for i in items])


# --- unidades ---
def test_conversiones():
    assert sal_g_a_sodio_mg(2.5) == pytest.approx(1000)
    assert g_a_mg(0.0428) == pytest.approx(42.8)
    assert sal_g_a_sodio_mg(None) is None and g_a_mg(None) is None
    assert sal_g_a_sodio_mg(0) == 0


# --- totales ---
def test_total_incompleto_es_minimo_y_no_cero(vault):
    vault.write_alimentos([_alimento("pan", sodio_mg_por_100=450), _alimento("palta")])
    t = calcular_totales_dia(
        _dia({"alimento_id": "pan", "cantidad": 200}, {"alimento_id": "palta", "cantidad": 100}),
        vault,
    )
    assert t.total.sodio_mg is None
    c = t.cobertura["sodio_mg"]
    assert (c.conocidos, c.total, c.minimo) == (1, 2, 900)
    assert describir(c, "mg") == "al menos 900 mg (falta 1 alimento)"
    assert describir(t.cobertura["potasio_mg"], "mg") == "sin datos"
    # Lo nuevo no degrada la fuente ni cambia kcal y macros.
    assert t.fuente == Fuente.CALCULADO and t.notas == []
    assert (t.total.kcal, t.total.proteina_g, t.total.grasa_g, t.total.carbo_g) == (300, 30, 15, 24)


def test_cero_conocido_cuenta_como_dato(vault):
    vault.write_alimentos([_alimento("aceite", sodio_mg_por_100=0)])
    t = calcular_totales_dia(_dia({"alimento_id": "aceite", "cantidad": 10}), vault)
    assert t.total.sodio_mg == 0 and t.cobertura["sodio_mg"].completo


def test_receta_incompleta_aporta_su_minimo_al_dia(vault):
    vault.write_alimentos([_alimento("soya", sodio_mg_por_100=5000), _alimento("arroz")])
    receta = Receta(
        id="chaufa",
        nombre="Chaufa",
        rendimiento_porciones=2,
        ingredientes=[
            IngredienteReceta(alimento_id="soya", cantidad=20),
            IngredienteReceta(alimento_id="arroz", cantidad=300),
        ],
    )
    vault.write_recetas([receta])
    r = calcular_receta(receta, vault)
    assert r.total.sodio_mg is None and r.por_porcion.sodio_mg is None
    assert r.cobertura["sodio_mg"].minimo == 1000
    t = calcular_totales_dia(
        _dia({"receta_id": "chaufa", "cantidad": 1, "unidad": "porcion"}), vault
    )
    c = t.cobertura["sodio_mg"]
    assert (c.conocidos, c.total, c.minimo) == (0, 1, 500)
    assert t.total.sodio_mg is None


# --- bóveda ---
ANTIGUO = """# Alimentos habituales

## arroz

```yaml
carbo_g_por_100: 28.0
extras: {}
fuente: null
grasa_g_por_100: 0.3
kcal_por_100: 130.0
marca: null
nombre: Arroz
notas: null
peso_referencia_g: null
proteina_g_por_100: 2.7
unidad_base: g
```
"""


def test_archivo_antiguo_se_lee_y_se_reescribe_igual(vault):
    vault.alimentos_path.parent.mkdir(parents=True)
    vault.alimentos_path.write_text(ANTIGUO, encoding="utf-8")
    alimentos = vault.read_alimentos()
    assert alimentos[0].sodio_mg_por_100 is None
    vault.write_alimentos(alimentos)
    assert vault.alimentos_path.read_text(encoding="utf-8").strip() == ANTIGUO.strip()
    assert not (vault.backup_root / "antes-de-nutrientes").exists()


def test_copia_permanente_solo_antes_del_primer_dato_nuevo(vault):
    copia = vault.backup_root / "antes-de-nutrientes" / vault.alimentos_path.name
    vault.write_alimentos([_alimento("arroz")])
    vault.write_alimentos([_alimento("arroz"), _alimento("pan")])
    antes = vault.alimentos_path.read_text(encoding="utf-8")
    vault.write_alimentos([_alimento("arroz", sodio_mg_por_100=5), _alimento("pan")])
    assert copia.read_text(encoding="utf-8") == antes
    vault.write_alimentos([_alimento("arroz", sodio_mg_por_100=9)])
    assert copia.read_text(encoding="utf-8") == antes
    texto = vault.alimentos_path.read_text(encoding="utf-8")
    assert "sodio_mg_por_100: 9" in texto and "potasio" not in texto


def test_sin_copia_si_el_archivo_ya_tenia_datos_nuevos(vault):
    vault.write_alimentos([_alimento("arroz", sodio_mg_por_100=5)])
    vault.write_alimentos([_alimento("arroz", sodio_mg_por_100=6)])
    assert not (vault.backup_root / "antes-de-nutrientes").exists()


# --- reportes ---
def test_reportes_muestran_minimos_y_se_releen(vault):
    vault.write_alimentos([_alimento("pan", sodio_mg_por_100=450), _alimento("palta")])
    otro = date(2026, 12, 19)
    vault.write_registro(_dia({"alimento_id": "pan", "cantidad": 200}, fecha=DIA))
    vault.write_registro(_dia({"alimento_id": "palta", "cantidad": 100}, fecha=otro))
    diario = generar_reporte_diario(DIA, vault)
    assert "| Sodio | 900 mg |" in vault.write_reporte_diario(diario).read_text(encoding="utf-8")
    assert vault.read_reporte_diario(DIA) == diario
    semanal = generar_reporte_semanal(date(2026, 12, 14), DIA, vault)
    assert semanal.promedios.sodio_mg is None
    c = semanal.cobertura["sodio_mg"]
    assert (c.conocidos, c.total, c.minimo) == (1, 2, 450)
    texto = vault.write_reporte_semanal(semanal).read_text(encoding="utf-8")
    assert "| Sodio | al menos 450 mg (falta 1 día) |" in texto


def test_reporte_sin_datos_nuevos_no_los_menciona(vault):
    vault.write_alimentos([_alimento("palta")])
    vault.write_registro(_dia({"alimento_id": "palta", "cantidad": 100}))
    texto = vault.write_reporte_diario(generar_reporte_diario(DIA, vault)).read_text(encoding="utf-8")
    assert "sodio" not in texto.lower() and "cobertura" not in texto


# --- fuentes ---
def test_open_food_facts_convierte_y_usa_sal_si_no_hay_sodio():
    c = _candidato({"product_name": "Pan", "nutriments": {
        "energy-kcal_100g": 250, "salt_100g": 1.25, "potassium_100g": 0.12,
        "sugars_100g": 3, "saturated-fat_100g": 0}})
    assert c.sodio_mg_por_100 == pytest.approx(500)
    assert c.potasio_mg_por_100 == pytest.approx(120)
    assert (c.azucares_g_por_100, c.grasa_saturada_g_por_100) == (3, 0)
    assert c.fosforo_mg_por_100 is None and c.fibra_g_por_100 is None


def test_sodio_declarado_gana_a_la_sal():
    c = _candidato({"product_name": "Pan", "nutriments": {"sodium_100g": 0.4, "salt_100g": 9}})
    assert c.sodio_mg_por_100 == pytest.approx(400)


def test_usda_lee_minerales_y_exige_la_unidad():
    def n(id_, u, v):
        return {"nutrientId": id_, "unitName": u, "value": v}

    c = _candidato_usda({"description": "Milk", "fdcId": 1, "foodNutrients": [
        n(1008, "KCAL", 61), n(1093, "MG", 43), n(1092, "MG", 132), n(1091, "G", 0.08),
        n(1063, "G", 4.8), n(1258, "G", 1.9), n(1079, "G", 0)]}, None)
    assert (c.sodio_mg_por_100, c.potasio_mg_por_100) == (43, 132)
    assert c.fosforo_mg_por_100 is None  # vino en otra unidad: se descarta
    assert (c.azucares_g_por_100, c.grasa_saturada_g_por_100, c.fibra_g_por_100) == (4.8, 1.9, 0)


# --- código de barras ---
def test_codigo_de_barras():
    assert es_codigo_barras("3 017620-422003") and not es_codigo_barras("1234567")
    url = URL_CODIGO.format(codigo=CODIGO)
    sesion = _Sesion({url: _Resp({"status": 1, "product": {"product_name": "Crema", "nutriments": {}}})})
    (c,) = buscar_por_codigo("3017620 422003", session=sesion)
    assert (c.nombre, c.codigo, c.kcal_por_100) == ("Crema", CODIGO, None)
    assert c.avisos
    assert "@" not in sesion.llamadas[0][2]["User-Agent"]


@pytest.mark.parametrize("resp", [_Resp({}, 404), _Resp({"status": 0})])
def test_codigo_desconocido(resp):
    url = URL_CODIGO.format(codigo=CODIGO)
    assert buscar_por_codigo(CODIGO, session=_Sesion({url: resp})) == []


def test_codigo_mal_escrito_o_sin_red():
    with pytest.raises(BusquedaError, match="revisa los números"):
        buscar_por_codigo("3017620422004", session=_Sesion({}))
    url = URL_CODIGO.format(codigo=CODIGO)
    with pytest.raises(BusquedaError, match="conexión"):
        buscar_por_codigo(CODIGO, session=_Sesion({url: requests.ConnectionError()}))


def test_buscador_con_codigo_solo_consulta_open_food_facts():
    def falla(*_a, **_k):
        raise AssertionError("no debe consultarse")

    vistos = []
    b = BuscadorAlimentos(
        off=falla, usda=falla, web=falla, traducir=falla, codigo=lambda c: vistos.append(c) or []
    )
    r = b.buscar(CODIGO)
    assert vistos == [CODIGO] and r.candidatos == [] and r.avisos
    apagado = BuscadorAlimentos(opciones=lambda: OpcionesBusqueda(open_food_facts=False), codigo=falla)
    with pytest.raises(BusquedaError, match="activa Open Food Facts"):
        apagado.buscar(CODIGO)


# --- completar ---
def _cand(**extra):
    base = dict(nombre="Rice", marca=None, unidad_base="g", codigo="FDC 1", url=None, **MACROS)
    return CandidatoAlimento(**{**base, **extra})


def test_completar_propone_solo_lo_que_falta():
    p = proponer(_alimento("arroz", sodio_mg_por_100=1), _cand(sodio_mg_por_100=9, potasio_mg_por_100=35))
    assert [(v["campo"], v["valor"]) for v in p["valores"]] == [("potasio_mg_por_100", 35)]
    assert p["avisos"] == []
    raro = proponer(_alimento("arroz"), _cand(kcal_por_100=350, unidad_base="ml", fibra_g_por_100=1))
    assert len(raro["avisos"]) == 2


def test_completar_no_reemplaza_ni_acepta_campos_ajenos():
    a = _alimento("arroz", notas="Mío")
    nuevo = aplicar(a, {"potasio_mg_por_100": 35, "fibra_g_por_100": None}, "Valores de USDA.")
    assert nuevo.potasio_mg_por_100 == 35 and nuevo.kcal_por_100 == 100
    assert nuevo.notas == "Mío\nCompletado (potasio): Valores de USDA."
    for malo in ({"kcal_por_100": 1}, {"nombre": "x"}, {}):
        with pytest.raises(ValueError):
            aplicar(a, malo, "")
    largo = _alimento("arroz", notas="x" * 990)
    assert aplicar(largo, {"potasio_mg_por_100": 1}, "USDA").notas == "x" * 990


def test_api_completar_no_guarda_hasta_confirmar(api):  # noqa: F811
    _ok(api.guardar_alimento({"nombre": "Arroz", **MACROS}))
    api._ctx.servicio.buscador = BuscadorAlimentos(
        off=lambda _t: [_cand(), _cand(nombre="B", potasio_mg_por_100=35)],
        usda=lambda *_a, **_k: [],
        traducir=lambda *_: "rice",
    )
    r = _ok(api.completar_alimento("arroz"))
    assert r["faltan"] == len(CAMPOS_EXTRA_POR_100)
    assert [o["nombre"] for o in r["opciones"]] == ["B"]
    assert "potasio_mg_por_100" not in _ok(api.alimentos())[0]
    _ok(api.guardar_completado("arroz", {"potasio_mg_por_100": 35}, r["opciones"][0]["notas"]))
    assert _ok(api.alimentos())[0]["potasio_mg_por_100"] == 35
    assert api.guardar_completado("arroz", {"potasio_mg_por_100": 1}, "")["ok"] is False
    assert api.completar_alimento("nada")["ok"] is False


# --- formulario y agente ---
def test_formulario_convierte_por_cantidad_y_conserva_al_editar(api):  # noqa: F811
    a = _ok(api.guardar_alimento({"nombre": "Galleta", "cantidad_referencia": 40, "sodio_mg_por_100": 200}))
    assert a["sodio_mg_por_100"] == pytest.approx(500)
    b = _ok(api.guardar_alimento({"id": a["id"], "nombre": "Galleta fina"}))
    assert b["sodio_mg_por_100"] == pytest.approx(500)
    c = _ok(api.guardar_alimento({"id": a["id"], "sodio_mg_por_100": None}))
    assert "sodio_mg_por_100" not in c


def test_alta_por_chat_convierte_sal():
    op = validar_operacion(
        {"tipo": "alta_alimento", "nombre": "Pan", "cantidad_referencia": 50, "sal_g_por_100": 0.5}
    )
    assert op.a_alimento([]).sodio_mg_por_100 == pytest.approx(400)


def test_mensaje_de_totales_del_agente(vault):
    vault.write_alimentos([_alimento("pan", sodio_mg_por_100=450), _alimento("palta")])
    vault.write_registro(
        _dia({"alimento_id": "pan", "cantidad": 200}, {"alimento_id": "palta", "cantidad": 100})
    )
    servicio = AgentService(vault, None, hoy=lambda: DIA)
    r = servicio.ejecutar(validar_operacion({"tipo": "consultar_totales"}), servicio.registro())
    assert "sodio al menos 900 mg (falta 1 alimento)" in r.mensaje
    assert "potasio" not in r.mensaje
    assert servicio.resumen_dia()["cobertura"]["sodio_mg"]["faltan"] == 1


def test_cobertura_vacia_no_esta_completa():
    assert not Cobertura(conocidos=0, total=0).completo
