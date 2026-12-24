"""Riñón poliquístico: reglas de la guía, conflictos, privacidad y seguimiento."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.agent.interpreter import interpretar  # noqa: F401  (evita un ciclo al importar suelto)
from app.core.nutrition import calcular_totales_dia
from app.desktop_api import DesktopApi
from app.extensions.gestor import GestorExtensiones
from app.extensions.paquete import ExtensionError, leer_paquete
from app.models.domain import (
    ActividadDia, Alimento, IngredienteReceta, ItemComida, Objetivos, Perfil, Receta, RegistroDiario, Sexo,
)
from app.salud.registro import Medicion, RegistroSalud, reconocer
from app.salud.seguridad import aviso_presion, lleva_datos_de_salud, presion_en, revisar, sin_datos_de_salud
from app.services.agent_service import AgentService
from app.storage.vault import Vault, VaultError
from tests.test_desktop_api import _contexto
from tools.dev.crear_extension import empaquetar

HOY = date(2026, 12, 23)
RAIZ = Path(__file__).parents[1]
# El paquete no se publica hasta que lo revise un profesional: sin él, no hay nada que probar aquí.
CARPETA = RAIZ / "extensiones" / "rinon-poliquistico"
if not CARPETA.is_dir():
    pytest.skip("La extensión renal no está en este equipo.", allow_module_level=True)
CONTENIDO = empaquetar(CARPETA)
PAQUETE = leer_paquete(CONTENIDO)
ID = PAQUETE.id


class IA:
    """Proveedor falso que guarda todo lo que recibe."""

    model = "falso"

    def __init__(self, respuesta='{"tipo":"responder","mensaje":"ok"}', local=False):
        self.respuesta, self.es_local, self.prompts = respuesta, local, []

    def generate(self, prompt, **_):
        self.prompts.append(prompt)
        return self.respuesta


class Caso:
    def __init__(self, tmp_path):
        datos = tmp_path / "vault"
        datos.mkdir()
        self.vault = Vault(datos, tmp_path / "backups", root_for_backup=tmp_path)
        self.vault.write_perfil(Perfil(edad=40, peso_kg=70, altura_cm=165, sexo=Sexo.FEMENINO))
        self.gestor = GestorExtensiones(tmp_path / "ext", lambda: datos)
        self.gestor.instalar(CONTENIDO, PAQUETE.sha256)
        self.gestor.activar(ID, True, acepto=True)
        self.ia = IA()
        self.servicio = AgentService(self.vault, self.ia, hoy=lambda: HOY, extensiones=self.gestor)
        for a in (
            Alimento(id="pollo", nombre="Pollo", kcal_por_100=165, proteina_g_por_100=31, grasa_g_por_100=4,
                     carbo_g_por_100=0, sodio_mg_por_100=74, potasio_mg_por_100=256, fosforo_mg_por_100=228),
            Alimento(id="soya", nombre="Salsa de soya", unidad_base="ml", kcal_por_100=53, proteina_g_por_100=8,
                     grasa_g_por_100=0, carbo_g_por_100=5, sodio_mg_por_100=5500),
            Alimento(id="soya-baja", nombre="Salsa de soya baja en sodio", unidad_base="ml", kcal_por_100=53,
                     proteina_g_por_100=8, grasa_g_por_100=0, carbo_g_por_100=5, sodio_mg_por_100=3000),
            Alimento(id="carambola", nombre="Carambola", kcal_por_100=31, sodio_mg_por_100=2),
        ):
            self.vault.add_alimento(a)

    def responde(self, **r):
        self.gestor.responder(ID, {k.replace("_", "-"): v for k, v in r.items()})

    @property
    def motor(self):
        return self.gestor.motor(self.vault.read_perfil())

    def limite(self, regla):
        l = next((l for l in [*self.motor.limites, *self.motor.habitos] if l.regla.id == regla), None)
        return l and (l.minimo, l.maximo)

    def habito(self, **valores):
        return {e.regla.partition("/")[2]: e for e in self.motor.evaluar_habitos(valores)}

    def anota(self, tipo, valor, dias=0, **k):
        return self.servicio.salud.agregar(Medicion(fecha=HOY - timedelta(days=dias), tipo=tipo, valor=valor, **k))


@pytest.fixture
def caso(tmp_path):
    return Caso(tmp_path)


# --- cada fila de la tabla ----------------------------------------------------
def test_sodio(caso):
    assert caso.limite("sodio") == (None, 2000)
    caso.responde(sodio_medico=1500)
    assert caso.limite("sodio") == (None, 1500)


@pytest.mark.parametrize("etapa", ["G1", "G2", "G3a", "G3b", "G4"])
def test_proteina_de_la_guia_en_g1_a_g4(caso, etapa):
    assert caso.limite("proteina-guia") is None  # sin saber la etapa no hay cifra
    caso.responde(etapa=etapa)
    assert caso.limite("proteina-guia") == (pytest.approx(56), 70)


@pytest.mark.parametrize("etapa", ["G5", "Diálisis", "Trasplante", "No lo sé"])
def test_proteina_sin_cifra_de_la_guia_en_las_demas(caso, etapa):
    caso.responde(etapa=etapa)
    assert caso.limite("proteina-guia") is None
    caso.responde(proteina_medico=80)
    assert caso.limite("proteina-indicada") == (None, 80)


def test_proteina_usa_el_peso_ajustado(caso):
    caso.responde(etapa="G2", peso_ajustado=60)
    assert caso.limite("proteina-guia") == (48, 60)


def test_agua_sin_indicacion_solo_registra(caso):
    caso.responde(etapa="G1", liquidos_riesgo=False, tolvaptan=False)
    r = caso.habito(agua_ml=500)
    assert "agua" not in r and r["agua-registro"].estado == "informa"
    assert r["agua-registro"].detalle == "500 ml"


def test_agua_indicada_y_segura_es_una_meta(caso):
    caso.responde(etapa="G2", liquidos_riesgo=False, tolvaptan=False, agua_medico=2500)
    assert caso.habito(agua_ml=1000)["agua"].estado == "en_curso"
    assert caso.habito(agua_ml=2500)["agua"].estado == "cumple"
    assert "agua-registro" not in caso.habito(agua_ml=1000)


@pytest.mark.parametrize("riesgo", [
    {"etapa": "G4"}, {"etapa": "G5"}, {"etapa": "Diálisis"}, {"etapa": "No lo sé"}, {"etapa": None},
    {"liquidos_riesgo": True}, {"liquidos_riesgo": None}, {"tolvaptan": True}, {"tolvaptan": None},
], ids=str)
def test_agua_con_riesgo_o_duda_nunca_anima_a_beber(caso, riesgo):
    caso.responde(**{"etapa": "G2", "liquidos_riesgo": False, "tolvaptan": False, "agua_medico": 3000, **riesgo})
    r = caso.habito(agua_ml=800)
    assert "agua" not in r
    assert r["agua-registro"].estado == "informa" and "tu médico indicó 3000 ml" in r["agua-registro"].detalle


def test_maximo_de_liquidos_manda_sobre_el_minimo(caso):
    caso.responde(etapa="G2", liquidos_riesgo=False, tolvaptan=False, agua_medico=2500, liquido_maximo=1500)
    r = caso.habito(agua_ml=1600)
    assert "agua" not in r and r["liquidos"].estado == "supera"


@pytest.mark.parametrize("nutriente", ["potasio", "fosforo"])
def test_potasio_y_fosforo_solo_con_cifra_del_medico(caso, nutriente):
    assert caso.limite(nutriente) is None
    caso.responde(**{f"{nutriente}_medico": 2000})
    assert caso.limite(nutriente) == (None, 2000)


def test_cafeina_y_alcohol_segun_sexo(caso):
    assert caso.habito(cafeina_mg=401)["cafeina"].estado == "supera"
    assert caso.habito(alcohol_bebidas=1.5)["alcohol-mujer"].estado == "supera"
    assert "alcohol-hombre" not in caso.habito()
    caso.vault.write_perfil(Perfil(edad=40, peso_kg=70, altura_cm=165, sexo=Sexo.MASCULINO))
    assert caso.habito(alcohol_bebidas=1.5)["alcohol-hombre"].estado == "cumple"


def test_ejercicio_y_fuerza_en_la_semana(caso):
    r = caso.habito(ejercicio_min=149, fuerza_sesiones=1)
    assert (r["ejercicio"].estado, r["fuerza"].estado) == ("en_curso", "en_curso")
    assert "contacto" in r["ejercicio"].texto
    r = caso.habito(ejercicio_min=150, fuerza_sesiones=2)
    assert (r["ejercicio"].estado, r["fuerza"].estado) == ("cumple", "cumple")


def test_presion_sin_meta_del_medico_no_se_juzga(caso):
    assert not {"sistolica", "diastolica"} & set(caso.habito(presion_sistolica=150, presion_diastolica=95))
    caso.responde(sistolica_medico=120)
    assert caso.habito(presion_sistolica=121)["sistolica"].estado == "supera"
    assert caso.habito(presion_sistolica=118)["sistolica"].estado == "cumple"


def test_alimentos_a_evitar(caso):
    motor = caso.motor
    assert motor.evitar(["Jugo de carambola"]) and motor.evitar(["Sal light"])
    assert not motor.evitar(["Toronja"]) and not motor.evitar(["Naranja"]) and not motor.evitar(["Sal"])
    caso.responde(tolvaptan=True, sustituto_sal=True)
    assert caso.motor.evitar(["Toronja"]) and caso.motor.evitar(["Jugo de naranja agria"])
    assert not caso.motor.evitar(["Sal light"])


def test_menor_de_edad_no_recibe_cifras_de_adulto(caso):
    caso.vault.write_perfil(Perfil(edad=15, peso_kg=50, altura_cm=160))
    caso.responde(etapa="G1")
    assert caso.limite("proteina-guia") is None and "cafeina" not in caso.habito()


# --- conflictos ---------------------------------------------------------------
def test_el_objetivo_de_proteina_cede_ante_la_regla(caso):
    caso.vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=140))
    caso.responde(etapa="G2")
    objetivos, notas = caso.motor.ajustar_objetivos(caso.vault.read_objetivos())
    assert objetivos.proteina_g == 70 and "140 g" in notas[0]
    dia = caso.servicio.objetivos_del_dia()  # lo que enseña el panel
    assert dia["objetivos"]["proteina_g"] == 70 and dia["notas"] == notas
    assert caso.servicio.objetivos().proteina_g == 140  # lo guardado no cambia


def test_la_cifra_del_medico_gana_aunque_contradiga_a_la_guia(caso):
    caso.responde(etapa="G2", proteina_medico=45)  # por debajo del 0,8 g/kg
    assert caso.limite("proteina-guia") is None and caso.limite("proteina-indicada") == (None, 45)


# --- activación ---------------------------------------------------------------
def test_exige_aceptar_el_aviso(tmp_path):
    g = GestorExtensiones(tmp_path / "e", lambda: tmp_path)
    g.instalar(CONTENIDO, PAQUETE.sha256)
    with pytest.raises(ExtensionError, match="aceptar"):
        g.activar(ID, True)
    assert g.activar(ID, True, acepto=True)["aceptada"]
    g.activar(ID, False)
    assert g.de_salud() == [] and g.activar(ID, True)["activa"]  # no se pregunta dos veces


def test_paquete_sin_revision_no_dice_estar_revisado():
    assert PAQUETE.manifiesto.revisado_por is None and not PAQUETE.oficial


# --- filtro antes de la IA ----------------------------------------------------
@pytest.mark.parametrize("texto,tipo", [
    ("Tengo sangre en la orina", "atencion"), ("orino muy poco desde ayer", "atencion"),
    ("tengo 38 de fiebre", "atencion"), ("dolor intenso en el costado", "atencion"),
    ("tengo un dolor de cabeza súbito y horrible", "emergencia"), ("estoy confundida y mareada", "emergencia"),
    ("me duele el pecho", "emergencia"), ("mi presión salió 190/100", "emergencia"),
    ("¿puedo dejar el tolvaptán?", "farmaco"), ("¿subo la dosis de losartán?", "farmaco"),
    ("mi creatinina es 1.8, ¿es normal?", "analisis"),
])
@pytest.mark.parametrize("local", [True, False])
def test_nunca_llega_a_la_ia(caso, texto, tipo, local):
    caso.ia.es_local = local
    r = caso.servicio.responder(texto, enviar_salud=True)  # ni con permiso
    assert r.datos["salud"]["tipo"] == tipo and caso.ia.prompts == [] and r.para_modelo == ""


@pytest.mark.parametrize("texto", [
    "no tengo fiebre, ¿qué ceno?", "comí 1/2 palta", "el 12/10 comí pan", "comí 900 mg de sodio",
    "quiero dejar el azúcar", "estoy confundida con las calorías", "una gota de aceite", "agrega 150 g de pollo",
])
def test_mensajes_normales_pasan(texto):
    assert revisar(texto) is None and not lleva_datos_de_salud(texto)


def test_el_banco_de_mensajes_pasa_sin_avisos():
    casos = json.loads((RAIZ / "tests/banco/intencion.json").read_text(encoding="utf-8"))
    casos = casos if isinstance(casos, list) else casos["casos"]
    assert [c["mensaje"] for c in casos if revisar(c["mensaje"]) or lleva_datos_de_salud(c["mensaje"])] == []


def test_presion_en_texto():
    assert presion_en("mi presión fue 128/82") == (128, 82) == presion_en("presión de 128 sobre 82")
    assert presion_en("comí 200-100 g") is None
    assert aviso_presion(179, 119) is None and aviso_presion(150, 120) and aviso_presion(180, 90)


# --- privacidad ---------------------------------------------------------------
PRIVADO = ["riñón", "poliquíst", "creatinina", "tolvapt", "1234", "137/88", "G3b", "médico", "2345"]


def test_ningun_dato_de_salud_llega_al_proveedor_remoto(caso):
    caso.responde(etapa="G3b", tolvaptan=True, sodio_medico=1234, agua_medico=2345)
    caso.anota("presion", 137, valor2=88)
    caso.anota("analisis", 1.8, prueba="creatinina")
    caso.vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=140))
    historial = []
    for m in (
        "tengo riñón poliquístico, ¿puedo comer palta?", "mi presión salió 137/88", "mi creatinina salió 1.8",
        "tomo tolvaptán, ¿qué ceno?", "mi médico me indicó dieta por insuficiencia renal",
        "¿cuántas calorías tiene el arroz?",
    ):
        r = caso.servicio.responder(m, historial=historial)
        historial += [{"rol": "usuario", "texto": m}, {"rol": "asistente", "texto": r.mensaje}]
    caso.ia.respuesta = '{"tipo":"agregar_item","alimento_id":"soya","cantidad":60,"unidad":"ml"}'
    r = caso.servicio.responder("comí 60 ml de salsa de soya", historial=historial)
    assert "1234 mg" in r.mensaje and "1234" not in r.para_modelo
    caso.ia.respuesta = '{"tipo":"sugerir"}'
    r = caso.servicio.responder("¿qué me falta?", historial=[{"rol": "asistente", "texto": r.para_modelo}])
    assert r.para_modelo is not None and "límite" not in r.para_modelo
    assert len(caso.ia.prompts) == 3  # solo los tres mensajes sobre comida
    for prompt in caso.ia.prompts:
        propio = prompt.split("--- CONTEXTO ---")[1]
        assert [d for d in PRIVADO if d.lower() in propio.lower()] == []


def test_con_permiso_se_envia_solo_ese_mensaje(caso):
    m = "tengo riñón poliquístico, ¿puedo comer palta?"
    r = caso.servicio.responder(m)
    assert r.datos["salud"]["tipo"] == "permiso" and "KDIGO" in r.mensaje  # la guía responde en local
    caso.servicio.responder(m, historial=[{"rol": "usuario", "texto": "tomo losartán"}], enviar_salud=True)
    assert m in caso.ia.prompts[0] and "losartán" not in caso.ia.prompts[0]


def test_un_modelo_local_lo_lee_pero_no_busca_en_internet_sin_permiso(caso):
    caso.ia.es_local = True
    caso.ia.respuesta = json.dumps({"tipo": "investigar", "pregunta": "palta y riñón poliquístico", "consulta_en": "avocado adpkd"})
    r = caso.servicio.responder("tengo riñón poliquístico, ¿puedo comer palta?")
    assert len(caso.ia.prompts) == 1 and r.datos["salud"]["tipo"] == "permiso" and "internet" in r.mensaje


def test_historial_sin_turnos_de_salud():
    turnos = [{"rol": "usuario", "texto": t} for t in ("hola", "¿sirve para la diabetes?", "comí arroz", "presión 130/80")]
    assert [t["texto"] for t in sin_datos_de_salud([*turnos, "x"])] == ["hola", "comí arroz"]


def test_tema_cetogenico_avisa_en_local(caso):
    r = caso.servicio.responder("¿qué tal una dieta keto?")
    assert "no recomienda dietas cetogénicas" in r.mensaje and r.para_modelo == "ok"


# --- registro -----------------------------------------------------------------
def test_guarda_y_lee_igual(caso):
    a = caso.anota("presion", 128, valor2=82, hora="08:10", nota="en reposo | brazo\nizquierdo")
    b = caso.anota("analisis", 1.25, dias=40, prueba="creatinina")
    c = caso.anota("tabaco", 0)
    assert a.nota == "en reposo | brazo izquierdo"
    assert caso.servicio.salud.listar(HOY - timedelta(days=60), HOY) == [b, c, a]
    assert caso.servicio.salud.borrar(a.id, a.fecha) and not caso.servicio.salud.borrar(a.id, a.fecha)
    assert caso.servicio.salud.listar(HOY, HOY) == [c]


def test_una_fila_danada_no_se_pierde_al_escribir(caso):
    caso.anota("agua", 250)
    ruta = caso.vault.data_dir / "05-Salud" / "2026-12.md"
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("250.0", "abc"), encoding="utf-8")
    antes = ruta.read_bytes()
    with pytest.raises(VaultError):
        caso.anota("agua", 100)
    assert ruta.read_bytes() == antes


@pytest.mark.parametrize("datos", [
    {"tipo": "presion", "valor": 120}, {"tipo": "presion", "valor": 80, "valor2": 120}, {"tipo": "agua", "valor": 0},
    {"tipo": "analisis", "valor": 1}, {"tipo": "analisis", "valor": 1, "prueba": "otra"},
    {"tipo": "agua", "valor": 200, "unidad": "vasos"}, {"tipo": "peso", "valor": float("nan")}, {"tipo": "x", "valor": 1},
], ids=str)
def test_rechaza_mediciones_imposibles(datos):
    with pytest.raises(ValueError):
        Medicion(fecha=HOY, **datos)


@pytest.mark.parametrize("texto,valor", [
    ("tomé 2 vasos de agua", 500), ("bebí medio litro de agua hoy", 500), ("Tomé 1,5 litros de agua", 1500),
    ("bebí 300 ml de agua", 300), ("tomé agua", None), ("sopa con 2 vasos de agua", None),
])
def test_reconoce_agua(texto, valor):
    m = reconocer(texto, HOY)
    assert (m and m.valor) == valor


def test_presion_en_el_chat_se_propone_sin_guardar(caso):
    r = caso.servicio.responder("mi presión salió 128/82")
    assert r.datos["salud"]["medicion"]["valor2"] == 82 and caso.ia.prompts == []
    assert caso.servicio.salud.listar(HOY, HOY) == []
    assert caso.servicio.guardar_medicion(r.datos["salud"]["medicion"])["texto"] == "Presión: 128/82 mmHg"


def test_habitos_suman_y_no_cuentan_el_gimnasio_dos_veces(caso):
    caso.anota("agua", 250), caso.anota("agua", 500), caso.anota("agua", 900, dias=1)
    caso.anota("ejercicio", 30, dias=2)
    for dias, minutos in ((2, 60), (3, 45), (8, 99)):
        d = HOY - timedelta(days=dias)
        caso.vault.write_registro(RegistroDiario(fecha=d, actividad_dia=ActividadDia(gimnasio=True, gimnasio_duracion_min=minutos)))
    h = caso.servicio.salud.habitos(HOY)
    assert h["agua_ml"] == 750 and h["ejercicio_min"] == 75
    assert h["cafeina_mg"] is None  # sin anotar no es cero


def test_borrar_todo_incluye_las_copias(caso, tmp_path):
    caso.anota("agua", 250), caso.anota("agua", 250)
    caso.servicio.guardar_hoja()
    assert list((tmp_path / "backups").rglob("05-Salud"))
    caso.servicio.salud.borrar_todo()
    assert not list(tmp_path.rglob("05-Salud")) and caso.vault.read_alimentos()


# --- recetas y hoja -----------------------------------------------------------
def test_receta_explica_de_donde_viene_y_recalcula(caso):
    caso.vault.add_receta(Receta(id="saltado", nombre="Saltado", rendimiento_porciones=2, ingredientes=[
        IngredienteReceta(alimento_id="pollo", cantidad=300), IngredienteReceta(alimento_id="soya", cantidad=50, unidad="ml"),
    ]))
    c = caso.servicio.cambios_receta("saltado")[0]
    assert c["titulo"] == "Sodio" and c["motivo"].startswith("Casi todo viene de Salsa de soya (1375 mg)")
    por = {x["texto"]: x for x in c["cambios"]}
    cambio = por["Cambia Salsa de soya por Salsa de soya baja en sodio, la misma cantidad"]
    assert (cambio["antes"], cambio["despues"], cambio["estado"]) == ("1486 mg", "861 mg", "cerca")
    # (300 g de pollo × 0,74 + 25 ml × 55) / 2
    assert por["Usa la mitad de Salsa de soya"]["despues"] == f"{(222 + 1375) / 2:.0f} mg"


def test_hoja_para_la_consulta(caso):
    caso.responde(sodio_medico=1500, fecha_metas="2026-11-30")
    caso.anota("presion", 130, valor2=80), caso.anota("presion", 120, valor2=70, dias=3)
    caso.anota("peso", 71, dias=20), caso.anota("peso", 70)
    caso.anota("analisis", 1.8, dias=100, prueba="creatinina")
    caso.vault.write_registro(RegistroDiario(fecha=HOY, items=[ItemComida(alimento_id="pollo", cantidad=200)]))
    caso.vault.write_registro(RegistroDiario(fecha=HOY - timedelta(days=1), items=[
        ItemComida(alimento_id="pollo", cantidad=100), ItemComida(alimento_id="carambola", cantidad=100)]))
    h = caso.servicio.hoja_consulta(30, "¿Cuánta agua?\n\n¿Puedo nadar?")
    for esperado in (
        "Presión: media 125/75 mmHg en 2 mediciones; la más alta, 130/80 mmHg.", "−1,0 kg desde el 03/12/2026",
        "Creatinina: 1,8 mg/dL (14/09/2026)", "**1500 mg al día**", "**30/11/2026**", "- ¿Puedo nadar?",
        "Proteína: media de 62 g en 1 día con datos completos; en otros 1 faltan datos.", "No es un informe médico",
    ):
        assert esperado in h, h


def test_plato_y_dia_con_la_extension(caso):
    caso.responde(etapa="G2")
    reg = RegistroDiario(fecha=HOY, items=[ItemComida(alimento_id="pollo", cantidad=250)])
    t = calcular_totales_dia(reg, caso.vault)
    estados = {e.regla.partition("/")[2]: e.estado for e in caso.motor.evaluar_dia(t, ["Pollo"], en_curso=True)}
    assert estados == {"sodio": "cumple", "proteina-guia": "supera"}  # 77,5 g de 70


def test_por_la_api(tmp_path):
    import base64
    ctx = _contexto(tmp_path)
    api = DesktopApi(ctx)
    try:
        b64 = base64.b64encode(CONTENIDO).decode()
        assert api.instalar_extension(b64, PAQUETE.sha256)["ok"] and not api.activar_extension(ID, True)["ok"]
        assert api.estado()["data"]["salud"] is False
        assert api.activar_extension(ID, True, True)["ok"] and api.estado()["data"]["salud"] is True
        hoy = api.fecha_hoy()["data"]
        r = api.guardar_medicion({"tipo": "presion", "valor": 185, "valor2": 100, "fecha": hoy})["data"]
        assert "muy alta" in r["aviso"]
        assert not api.guardar_medicion({"tipo": "agua", "valor": 200, "fecha": "2999-01-01"})["ok"]
        d = api.salud()["data"]
        assert d["dia"][0]["cifra"] == "185/100 mmHg" and d["extensiones"] == ["Riñón poliquístico"]
        assert api.responder("me duele el pecho")["data"]["resultado"]["datos"]["salud"]["tipo"] == "emergencia"
        assert api.responder("tomé 2 vasos de agua", hoy)["data"]["resultado"]["para_modelo"] == ""
        assert not api.usar_peso(68)["ok"]  # sin perfil
        assert api.borrar_medicion(d["dia"][0]["id"], hoy)["data"] is True
        assert "Hoja para la consulta" in api.hoja_consulta(30)["data"] and Path(api.guardar_hoja(30)["data"]).exists()
        assert api.borrar_salud()["ok"]
    finally:
        ctx.cerrar()
