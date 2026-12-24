"""Extensiones: formato cerrado, reglas prudentes y datos que no salen del equipo."""

import base64
import copy
import importlib.util
import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from app.core.nutrition import calcular_totales_dia
from app.core.reports import generar_reporte_diario, generar_reporte_semanal
from app.core.sugerencias import sugerir
from app.desktop_api import DesktopApi
from app.extensions.gestor import GestorExtensiones
from app.extensions.paquete import ARCHIVOS, MAX_JSON, MAX_PAQUETE, ExtensionError, leer_paquete
from app.extensions.reglas import Medida
from app.models.domain import Alimento, IngredienteReceta, ItemComida, Objetivos, Perfil, Receta, RegistroDiario
from app.services.agent_service import AgentService
from app.storage.vault import Vault
from tests.test_desktop_api import _contexto

HOY = date(2026, 12, 23)
RAIZ = Path(__file__).parents[1]

BASE = {
    "manifiesto.json": {
        "formato": 1, "id": "prueba", "nombre": "Prueba", "version": "1.0.0", "app_minima": "0.4.0",
        "descripcion": "d", "autor": "a", "alcance": "Solo para pruebas.",
    },
    "reglas.json": {"reglas": [
        {"tipo": "maximo", "id": "sodio", "metrica": "sodio_mg", "maximo": {"valor": 2000}, "texto": "t", "fuente": "f"},
    ]},
    "textos.json": {"mensajes": {"t": "Texto SECRETO-EXT."}},
    "fuentes.json": {"fuentes": [{"id": "f", "titulo": "Guía", "url": "https://example.org/guia", "anio": 2025}]},
}


def datos(*reglas, **manifiesto):
    d = copy.deepcopy(BASE)
    if reglas:
        d["reglas.json"]["reglas"] = [{"texto": "t", "fuente": "f", **r} if r["tipo"] != "preguntar" else {"texto": "t", **r} for r in reglas]
    d["manifiesto.json"].update(manifiesto)
    return d


def zipear(d, extra=(), compresion=zipfile.ZIP_DEFLATED):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", compresion) as z:
        for k, v in d.items():
            z.writestr(k, v if isinstance(v, (str, bytes)) else json.dumps(v))
        for k, v in extra:
            z.writestr(k, v)
    return b.getvalue()


def maximo(metrica, valor, id_="m", **k):
    return {"tipo": "maximo", "id": id_, "metrica": metrica, "maximo": {"valor": valor}, **k}


# --- paquetes que se rechazan -------------------------------------------------
@pytest.mark.parametrize("nombre", ["../fuera.json", "..\\fuera.json", "/abs.json", "C:\\x.json", "codigo.py", "sub/"])
def test_rechaza_archivos_ajenos(nombre):
    with pytest.raises(ExtensionError, match="debe contener solo"):
        leer_paquete(zipear(datos(), extra=[(nombre, "x")]))


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_rechaza_archivo_duplicado_o_ausente():
    with pytest.raises(ExtensionError):
        leer_paquete(zipear(datos(), extra=[("reglas.json", "{}")]))
    d = datos()
    del d["fuentes.json"]
    with pytest.raises(ExtensionError):
        leer_paquete(zipear(d))


def test_rechaza_bomba_zip_y_archivo_grande():
    bomba = datos()
    bomba["textos.json"] = b" " * (200 * 1024 * 1024 // 10)
    contenido = zipear(bomba)
    assert len(contenido) < MAX_PAQUETE < 20 * MAX_JSON
    with pytest.raises(ExtensionError, match="demasiado grande"):
        leer_paquete(contenido)
    with pytest.raises(ExtensionError, match="demasiado grande"):
        leer_paquete(b"x" * (MAX_PAQUETE + 1))


def test_rechaza_tamano_declarado_falso():
    d = datos()
    d["textos.json"] = b" " * (MAX_JSON * 3)
    c = bytearray(zipear(d))
    real, falso = (MAX_JSON * 3).to_bytes(4, "little"), (10).to_bytes(4, "little")
    assert bytes(c).count(real) >= 2
    with pytest.raises(ExtensionError):
        leer_paquete(bytes(c).replace(real, falso))


@pytest.mark.parametrize("contenido", [b"", b"hola", zipear(BASE)[:-30], zipear(BASE, compresion=zipfile.ZIP_BZIP2)],
                         ids=["vacio", "texto", "cortado", "bzip2"])
def test_rechaza_archivo_danado(contenido):
    with pytest.raises(ExtensionError):
        leer_paquete(contenido)


@pytest.mark.parametrize("texto", ["[]", "{", '{"a":1,"a":2}', '{"reglas": NaN}', "[" * 100_000, b"\xff\xfe"],
                         ids=["lista", "cortado", "repetida", "nan", "anidado", "utf8"])
def test_rechaza_json_peligroso(texto):
    d = datos()
    d["reglas.json"] = texto
    with pytest.raises(ExtensionError):
        leer_paquete(zipear(d))


@pytest.mark.parametrize("regla", [
    maximo("sodio_mg", 10, codigo="import os"),
    maximo("__class__", 10),
    maximo("sodio_mg", -1),
    maximo("sodio_mg", "10"),
    maximo("sodio_mg", 10, id_="../x"),
    maximo("sodio_mg", 10, texto="no-existe"),
    maximo("sodio_mg", 10, fuente="no-existe"),
    maximo("sodio_mg", 10, cuando=[{"dato": "nombre", "operador": "igual", "valor": "x"}]),
    maximo("sodio_mg", 10, cuando=[{"dato": "edad", "operador": "eval", "valor": 1}]),
    maximo("sodio_mg", 10, cuando=[{"dato": "respuesta:nada", "operador": "igual", "valor": True}]),
    {"tipo": "ejecutar", "id": "x"},
    {"tipo": "maximo", "id": "x", "metrica": "kcal", "maximo": {}},
    {"tipo": "maximo", "id": "x", "metrica": "kcal", "minimo": {"valor": 1}},
    {"tipo": "rango", "id": "x", "metrica": "kcal", "minimo": {"valor": 9}, "maximo": {"valor": 1}},
    {"tipo": "evitar", "id": "x", "alimentos": []},
])
def test_rechaza_reglas_no_admitidas(regla):
    with pytest.raises(ExtensionError):
        leer_paquete(zipear(datos(regla)))


@pytest.mark.parametrize("cambio", [
    {"id": "nul"}, {"id": "../x"}, {"version": "1"}, {"extra": 1}, {"app_minima": "99.0.0"}, {"formato": 2},
])
def test_rechaza_manifiesto(cambio):
    with pytest.raises(ExtensionError):
        leer_paquete(zipear(datos(**cambio)))


@pytest.mark.parametrize("url", ["http://example.org/x", "javascript:alert(1)", "file:///c:/x", 'https://e.org/"onclick'])
def test_rechaza_enlaces_no_seguros(url):
    d = datos()
    d["fuentes.json"]["fuentes"][0]["url"] = url
    with pytest.raises(ExtensionError):
        leer_paquete(zipear(d))


# --- montaje ------------------------------------------------------------------
class Caso:
    def __init__(self, tmp_path):
        self.vault = Vault(tmp_path / "data", tmp_path / "backups")
        self.vault.write_perfil(Perfil(edad=40, peso_kg=60, altura_cm=165))
        self.vault.write_alimentos([
            Alimento(id="pollo", nombre="Pollo", unidad_base="g", kcal_por_100=165, proteina_g_por_100=31, grasa_g_por_100=4, carbo_g_por_100=0, sodio_mg_por_100=70),
            Alimento(id="jamon", nombre="Jamón", unidad_base="g", kcal_por_100=145, proteina_g_por_100=21, grasa_g_por_100=6, carbo_g_por_100=1, sodio_mg_por_100=1200),
            Alimento(id="queso", nombre="Queso fresco", unidad_base="g", kcal_por_100=260, proteina_g_por_100=30, grasa_g_por_100=18, carbo_g_por_100=3),
        ])
        self.gestor = GestorExtensiones(tmp_path / "ext", lambda: self.vault.data_dir)
        self.servicio = AgentService(self.vault, hoy=lambda: HOY, extensiones=self.gestor)

    def poner(self, *reglas, **k):
        c = zipear(datos(*reglas, **k))
        p = leer_paquete(c)
        self.gestor.instalar(c, p.sha256)
        self.gestor.activar(p.id, True)
        return self

    @property
    def motor(self):
        return self.gestor.motor(self.vault.read_perfil())

    def dia(self, **gramos):
        reg = RegistroDiario(fecha=HOY, items=[ItemComida(alimento_id=k, cantidad=v) for k, v in gramos.items()])
        self.vault.write_registro(reg)
        return self.servicio.resumen_dia(HOY)["reglas"]


@pytest.fixture
def caso(tmp_path):
    return Caso(tmp_path)


# --- reglas -------------------------------------------------------------------
@pytest.mark.parametrize("dia,estado", [
    ({"pollo": 100}, "cumple"),
    ({"jamon": 140}, "cerca"),
    ({"jamon": 200}, "supera"),
    ({"pollo": 100, "queso": 50}, "sin_datos"),  # falta un dato: nunca «cumple»
    ({"jamon": 200, "queso": 50}, "supera"),  # lo conocido ya lo pasa
    ({}, "sin_datos"),
])
def test_maximo_del_dia(caso, dia, estado):
    (r,) = caso.poner().dia(**dia)
    assert r["estado"] == estado


def test_minimo_y_rango(caso):
    caso.poner(
        {"tipo": "minimo", "id": "a", "metrica": "proteina_g", "minimo": {"valor": 60}},
        {"tipo": "rango", "id": "b", "metrica": "kcal", "minimo": {"valor": 100}, "maximo": {"valor": 1000}},
    )
    assert [r["estado"] for r in caso.dia(pollo=100)] == ["en_curso", "cumple"]
    assert [r["estado"] for r in caso.dia(pollo=200)] == ["cumple", "cumple"]


def test_por_kg_usa_el_peso(caso):
    caso.poner({"tipo": "maximo", "id": "p", "metrica": "proteina_g", "maximo": {"valor": 1, "por_kg": True}})
    assert "máximo de 60 g" in caso.dia(pollo=100)[0]["detalle"]
    assert caso.gestor.motor(None).limites == []


def test_la_respuesta_manda_sobre_la_referencia(caso):
    caso.poner(
        {"tipo": "preguntar", "id": "meta", "respuesta": "numero", "maximo": 5000},
        {"tipo": "maximo", "id": "s", "metrica": "sodio_mg", "maximo": {"valor": 2000, "respuesta": "meta"}},
        {"tipo": "maximo", "id": "k", "metrica": "potasio_mg", "maximo": {"respuesta": "meta"}},
    )
    assert [l.maximo for l in caso.motor.limites] == [2000]  # sin respuesta no hay meta de potasio
    assert caso.motor.pendientes[0].regla == "k"
    assert caso.gestor.listar(None)["extensiones"][0]["sin_aplicar"][0]["falta"].startswith("la cifra de tu médico")
    caso.gestor.responder("prueba", {"meta": 1500})
    assert [l.maximo for l in caso.motor.limites] == [1500, 1500]
    with pytest.raises(ExtensionError):
        caso.gestor.responder("prueba", {"meta": 9999})


def test_condiciones(caso):
    si = {"dato": "respuesta:p", "operador": "igual", "valor": True}
    caso.poner(
        {"tipo": "preguntar", "id": "p", "respuesta": "si_no"},
        maximo("kcal", 1, "joven", cuando=[{"dato": "edad", "operador": "hasta", "valor": 20}]),
        maximo("kcal", 1, "si", cuando=[si]),
    )
    assert caso.motor.limites == [] and [p.regla for p in caso.motor.pendientes] == ["si"]
    caso.gestor.responder("prueba", {"p": True})
    assert [l.regla.id for l in caso.motor.limites] == ["si"]
    caso.gestor.responder("prueba", {"p": False})
    assert caso.motor.limites == [] and caso.motor.pendientes == []


def test_evitar_por_nombre_tambien_en_recetas(caso):
    caso.poner({"tipo": "evitar", "id": "e", "alimentos": ["jamones"], "salvo": ["sin sal"]})
    caso.vault.write_recetas([Receta(id="r", nombre="Rollo", rendimiento_porciones=1, ingredientes=[IngredienteReceta(alimento_id="jamon", cantidad=30)])])
    assert caso.dia(pollo=100) == []
    assert caso.dia(jamon=10)[0]["detalle"] == "Jamón"
    assert caso.servicio.reglas_receta("r")[0].tipo == "evitar"
    assert caso.motor.evitar(["Jamón cocido"]) and not caso.motor.evitar(["Jamón sin sal"])


def test_receta_por_porcion(caso):
    caso.poner()
    def receta(g, porciones, **k):
        caso.vault.write_recetas([Receta(id="r", nombre="R", rendimiento_porciones=porciones, ingredientes=[IngredienteReceta(alimento_id="jamon", cantidad=g)], **k)])
        return caso.servicio.reglas_receta("r")[0]
    assert receta(200, 1).estado == "supera"
    assert receta(200, 2).estado == "cerca" and "60 %" in receta(200, 2).detalle
    assert receta(200, 6).estado == "cumple"
    assert receta(200, 6, al_gusto=["sal"]).estado == "sin_datos"


def test_plato_suma_lo_ya_registrado(caso):
    caso.poner()
    calc = Medida(500.0)
    def estado(**dia):
        caso.dia(**dia)
        t = calcular_totales_dia(caso.vault.read_registro(HOY), caso.vault)
        return caso.motor.evaluar_porcion({"sodio_mg": calc}, [], t)[0]
    assert estado().estado == "cumple"
    assert estado(jamon=10).estado == "cumple"
    assert estado(jamon=10, queso=10).estado == "sin_datos"
    assert estado(jamon=100).estado == "cerca"
    assert estado(jamon=150).estado == "supera" and "2300 mg" in estado(jamon=150).detalle


# --- sugerencias ----------------------------------------------------------------
def test_la_regla_manda_sobre_el_objetivo_y_lo_explica(caso):
    caso.vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=150))
    caso.poner(maximo("proteina_g", 60))
    r = caso.servicio.sugerir(HOY)
    assert "proteína (60 g)" in r["mensaje"] and "150 g" in r["mensaje"] and "«Prueba»" in r["mensaje"]
    reg = RegistroDiario(fecha=HOY, items=[ItemComida(alimento_id="pollo", cantidad=190)])
    r = sugerir(caso.vault, reg, caso.motor)
    assert not [a for a in r["acciones"] if a["capacidad"] == "agregar_item"]


def test_no_sugiere_lo_que_se_pasa_ni_lo_que_hay_que_evitar(caso):
    caso.vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=100))
    ids = lambda: [a["operacion"].get("alimento_id") for a in caso.servicio.sugerir(HOY)["acciones"]]  # noqa: E731
    assert "jamon" in ids()
    caso.poner(maximo("sodio_mg", 300))
    assert "jamon" not in ids() and ids()[0] == "pollo"
    assert "sin dato de sodio" in caso.servicio.sugerir(HOY)["mensaje"]  # el queso no se da por bueno
    caso.poner({"tipo": "evitar", "id": "e", "alimentos": ["pollo"]}, id="otra")
    assert "pollo" not in ids()


def test_lo_sugerido_cabe_en_todos_los_limites(caso):
    caso.vault.write_objetivos(Objetivos(kcal_diarias=3000, proteina_g=300))
    caso.poner(maximo("sodio_mg", 205), maximo("grasa_g", 9, "g"))
    a = caso.servicio.sugerir(HOY)["acciones"][0]["operacion"]
    reg = RegistroDiario(fecha=HOY, items=[ItemComida(alimento_id=a["alimento_id"], cantidad=a["cantidad"])])
    assert all(e.estado != "supera" for e in caso.motor.evaluar_dia(calcular_totales_dia(reg, caso.vault), []))


# --- chat, reportes y privacidad --------------------------------------------------
def test_el_chat_avisa_solo_al_cruzar_el_limite(caso):
    caso.poner()
    def registrar():
        return caso.servicio.ejecutar_accion({"tipo": "agregar_item", "alimento_id": "jamon", "cantidad": 180}, HOY)
    r = caso.servicio.ejecutar(registrar().operacion, caso.servicio.registro(HOY), confirmado=True)
    assert "**Prueba:** sodio, 2160 mg de un máximo de 2000 mg" in r.mensaje
    r = caso.servicio.ejecutar(registrar().operacion, caso.servicio.registro(HOY), confirmado=True)
    assert "Prueba" not in r.mensaje


def test_reportes(caso):
    caso.poner().dia(jamon=200)
    nota = generar_reporte_diario(HOY, caso.vault, caso.motor).notas[-1]
    assert "Sodio" in nota and "por encima del límite" in nota
    assert "por encima del límite 1 día (de 1 con datos)" in generar_reporte_semanal(HOY, HOY, caso.vault, caso.motor).notas[0]
    assert not any("Prueba" in n for n in generar_reporte_diario(HOY, caso.vault).notas)


def test_nada_de_la_extension_llega_a_la_ia(caso):
    enviados = []

    class IA:
        model, es_local, admite_imagenes = "x", False, False

        def generate(self, prompt, **k):
            enviados.append(f"{prompt} {k}")
            return '{"tipo": "sugerir"}'

    caso.poner(
        {"tipo": "preguntar", "id": "meta", "respuesta": "numero"},
        {"tipo": "maximo", "id": "s", "metrica": "sodio_mg", "maximo": {"respuesta": "meta"}},
        nombre="NOMBRE-SALUD",
    )
    caso.gestor.responder("prueba", {"meta": 1234})
    caso.vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=100))
    caso.servicio.proveedor = IA()
    caso.servicio.responder("qué me falta hoy", fecha=HOY)
    assert enviados
    for secreto in ("SECRETO-EXT", "NOMBRE-SALUD", "1234"):
        assert not any(secreto in e for e in enviados)


# --- instalar, actualizar, quitar ---------------------------------------------------
def test_ciclo_de_vida(caso):
    g = caso.gestor
    v1 = zipear(datos({"tipo": "preguntar", "id": "p", "respuesta": "si_no"}))
    g.instalar(v1, leer_paquete(v1).sha256)
    assert g.motor(None) is None  # instalar no activa
    g.activar("prueba", True)
    g.responder("prueba", {"p": True})
    v2 = zipear(datos({"tipo": "preguntar", "id": "p", "respuesta": "si_no"}, version="1.10.0"))
    g.instalar(v2, leer_paquete(v2).sha256)
    f = g.listar()["extensiones"][0]
    assert (f["version"], f["activa"], f["preguntas"][0]["valor"]) == ("1.10.0", True, True)
    with pytest.raises(ExtensionError, match="más nueva"):
        g.instalar(v1, leer_paquete(v1).sha256)
    g.quitar("prueba")
    assert g.listar() == {"extensiones": [], "danadas": []}
    respuestas = caso.vault.data_dir / "05-Extensiones" / "prueba.md"
    assert respuestas.exists()  # se conservan salvo que se pida
    g.instalar(v1, leer_paquete(v1).sha256)
    assert g.listar()["extensiones"][0]["preguntas"][0]["valor"] is True
    g.quitar("prueba", borrar_respuestas=True)
    assert not respuestas.exists()


def test_solo_se_instala_lo_revisado(caso):
    with pytest.raises(ExtensionError, match="revisaste"):
        caso.gestor.instalar(zipear(datos()), "0" * 64)


def test_paquete_alterado_se_avisa_y_no_se_aplica(caso, tmp_path):
    caso.poner()
    (tmp_path / "ext" / "prueba.nutriext").write_bytes(zipear(datos(maximo("sodio_mg", 9000))))
    otro = GestorExtensiones(tmp_path / "ext", lambda: caso.vault.data_dir)
    assert otro.motor(None) is None and otro.danadas_activas() == ["prueba"]
    (tmp_path / "ext" / "prueba.nutriext").unlink()
    otro = GestorExtensiones(tmp_path / "ext", lambda: caso.vault.data_dir)
    assert otro.danadas_activas() == ["prueba"]
    otro.quitar("prueba")
    assert otro.danadas_activas() == []


@pytest.mark.parametrize("id_", ["../../x", "a/b", "", "C:x"])
def test_identificador_malicioso_no_toca_archivos(caso, id_):
    with pytest.raises(ExtensionError):
        caso.gestor.quitar(id_, borrar_respuestas=True)


def test_por_la_api(tmp_path):
    api = DesktopApi(_contexto(tmp_path))
    b64 = "data:application/zip;base64," + base64.b64encode(zipear(datos())).decode()
    ficha = api.revisar_extension(b64)["data"]
    assert ficha["oficial"] is False and ficha["version_instalada"] is None
    assert api.extensiones()["data"]["extensiones"] == []  # revisar no instala
    assert api.instalar_extension(b64, ficha["sha256"])["ok"]
    assert api.activar_extension("prueba", True)["data"]["activa"]
    api.guardar_ajustes({"proveedor": "ninguno"})  # reconstruye el servicio
    assert api.resumen_dia()["data"]["reglas"][0]["estado"] == "sin_datos"
    assert api.quitar_extension("prueba")["data"]["extensiones"] == []
    assert api.revisar_extension("???")["ok"] is False


def test_el_ejemplo_del_repositorio_es_valido():
    ruta = RAIZ / "tools" / "dev" / "crear_extension.py"
    spec = importlib.util.spec_from_file_location("crear_extension", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    contenido = modulo.empaquetar(RAIZ / "docs" / "ejemplos" / "mas-fibra-menos-sal")
    p = leer_paquete(contenido)
    assert p.id == "mas-fibra-menos-sal" and modulo.empaquetar(RAIZ / "docs" / "ejemplos" / "mas-fibra-menos-sal") == contenido
    assert set(ARCHIVOS) == {f.name for f in (RAIZ / "docs" / "ejemplos" / "mas-fibra-menos-sal").iterdir()}
