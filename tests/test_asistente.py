"""Asistente contextual: acciones reales, sin insistir y sin escribir solo."""

from datetime import date
from itertools import product

import pytest

from app.agent.operations import ResponderOp, validar_operacion
from app.assistant.capacidades import CAPACIDADES, Accion, Estado, decir, ir_a, operar
from app.assistant.contextual import MAX_ACCIONES, AsistenteContextual
from app.models.domain import Alimento, IngredienteReceta, Objetivos, Receta
from app.services.agent_service import AgentService, Resultado
from app.settings_store import AjustesAsistente
from app.storage.vault import Vault

HOY = date(2026, 12, 23)


class IA:
    model = "falso"
    admite_imagenes = True

    def __init__(self):
        self.llamadas = 0

    def generate(self, *_, **__):
        self.llamadas += 1
        return "{}"


class Montaje:
    def __init__(self, tmp_path, ia=True, estado=None):
        self.vault = Vault(tmp_path / "data", tmp_path / "backups")
        self.vault.write_alimentos([
            Alimento(id="arroz", nombre="Arroz", unidad_base="g", kcal_por_100=130, proteina_g_por_100=3, carbo_g_por_100=28),
            Alimento(id="pollo", nombre="Pollo", unidad_base="g", kcal_por_100=165, proteina_g_por_100=31, carbo_g_por_100=0),
            Alimento(id="huevo", nombre="Huevo", unidad_base="g", kcal_por_100=150, proteina_g_por_100=13, peso_referencia_g=50),
        ])
        self.ia = IA() if ia else None
        self.servicio = AgentService(self.vault, self.ia, hoy=lambda: HOY)
        if estado:
            self.servicio.estado_capacidades = lambda: estado
        self.activo, self.memoria = True, AjustesAsistente()
        self.asistente = AsistenteContextual(
            lambda: self.servicio, activo=lambda: self.activo, leer=lambda: self.memoria,
            guardar=lambda m: setattr(self, "memoria", m),
        )

    def objetivos(self):
        self.vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=150))
        return self

    def turno(self, resultado):
        return self.asistente.acciones(resultado, HOY)

    def hacer(self, **op):
        return self.turno(self.servicio.ejecutar(validar_operacion(op)))


TODO = Estado(ia=True, fotos=True, web=True, literatura=True, alimentos=True)


@pytest.fixture
def m(tmp_path):
    return Montaje(tmp_path, estado=TODO)


def charla():
    return Resultado(mensaje="Hola", operacion=ResponderOp(tipo="responder", mensaje="Hola"))


# --- capacidades ------------------------------------------------------------
def test_accion_solo_admite_operaciones_reales():
    with pytest.raises(ValueError):
        Accion(capacidad="borrar_todo", etiqueta="x", operacion={"tipo": "borrar_todo"})
    with pytest.raises(ValueError):
        operar("agregar_item", "sin alimento", cantidad=1)
    with pytest.raises(ValueError):
        Accion(capacidad="historial", etiqueta="x")
    with pytest.raises(ValueError):
        Accion(capacidad="sugerir", etiqueta="x", destino="historial")


@pytest.mark.parametrize("valores", list(product([True, False], repeat=5)))
def test_nunca_se_ofrece_algo_no_disponible(tmp_path, valores):
    estado = Estado(*valores)
    m = Montaje(tmp_path, estado=estado).objetivos()
    ofrecidas = [
        *m.hacer(tipo="agregar_item", alimento_id="arroz", cantidad=100),
        *m.hacer(tipo="sugerir"),
        *m.turno(charla()),
    ]
    b = m.asistente.bienvenida(HOY, 13)
    ofrecidas += b["ejemplos"] + (b["proactiva"] or {"acciones": []})["acciones"]
    assert ofrecidas
    for a in ofrecidas:
        assert CAPACIDADES[a.capacidad].disponible(estado), a


def test_las_reglas_no_gastan_ia(tmp_path):
    m = Montaje(tmp_path).objetivos()
    m.hacer(tipo="agregar_item", alimento_id="arroz", cantidad=100)
    m.turno(charla())
    m.asistente.bienvenida(HOY, 20)
    assert m.ia.llamadas == 0


# --- después de cada respuesta ----------------------------------------------
def test_tras_registrar(m):
    m.objetivos()
    acciones = m.hacer(tipo="agregar_item", alimento_id="arroz", cantidad=100)
    assert [a.capacidad for a in acciones] == ["sugerir", "consultar_totales", "importar"]


def test_sin_objetivos_ofrece_fijarlos(m):
    assert m.hacer(tipo="agregar_item", alimento_id="arroz", cantidad=100)[0].destino == "objetivos"


def test_otro_dia_no_pregunta_que_falta(m):
    m.objetivos()
    r = m.servicio.ejecutar(validar_operacion({"tipo": "consultar_totales", "fecha": "2026-12-20"}))
    assert "sugerir" not in [a.capacidad for a in m.asistente.acciones(r, date(2026, 12, 20))]


def test_sugerir_trae_botones_exactos(m):
    m.objetivos()
    acciones = m.hacer(tipo="sugerir")
    assert 1 <= len(acciones) <= MAX_ACCIONES
    assert acciones[0].operacion["alimento_id"] == "pollo" and acciones[0].clave is None


def test_no_propone_comer_aceite(m):
    m.vault.write_objetivos(Objetivos(kcal_diarias=2000, grasa_g=60))
    m.vault.write_alimentos([Alimento(id="aceite", nombre="Aceite", unidad_base="g", kcal_por_100=900, grasa_g_por_100=100),
                             Alimento(id="palta", nombre="Palta", unidad_base="g", kcal_por_100=160, grasa_g_por_100=15)])
    assert m.hacer(tipo="sugerir")[0].operacion["alimento_id"] == "palta"


def test_nada_mientras_hay_una_confirmacion_pendiente(m):
    m.hacer(tipo="agregar_item", alimento_id="arroz", cantidad=100)
    assert m.hacer(tipo="eliminar_item", indice=1) == []


def test_error_de_busqueda_sin_web(tmp_path):
    m = Montaje(tmp_path, estado=Estado(ia=True, alimentos=True))
    op = validar_operacion({"tipo": "buscar_alimento", "consulta": "x"})
    acciones = m.turno(Resultado(mensaje="no", operacion=op, error="busqueda"))
    assert [a.destino for a in acciones] == ["busqueda", "alimentos"]


def test_investigar_a_fondo_conserva_la_pregunta(m):
    op = validar_operacion({"tipo": "investigar", "pregunta": "¿El café deshidrata?", "consulta_en": "coffee hydration"})
    (a,) = m.turno(Resultado(mensaje="r", operacion=op, datos={"investigacion": True}))
    assert a.operacion == {"tipo": "investigar", "pregunta": "¿El café deshidrata?", "tema": "nutricion",
                           "consulta_en": "coffee hydration", "modo": "profundo"}
    # Un tema ajeno se declinó: no hay nada que ampliar.
    assert m.turno(Resultado(mensaje="fuera de tema", operacion=op)) == []


# --- no insistir ------------------------------------------------------------
def test_no_se_repite_en_cinco_turnos(m):
    m.memoria = AjustesAsistente(descubiertas=["foto"])
    vistos = [bool(m.turno(charla())) for _ in range(7)]
    assert vistos == [True, False, False, False, False, False, True]


def test_no_ofrece_lo_que_se_acaba_de_pedir(m):
    m.objetivos().hacer(tipo="sugerir")
    acciones = m.hacer(tipo="agregar_item", alimento_id="arroz", cantidad=100)
    assert "sugerir" not in [a.capacidad for a in acciones]


def test_tras_tres_descartes_desaparece_y_usarla_lo_olvida(m):
    for _ in range(3):
        m.asistente.descartar(["registrar:arroz"])
    assert m.memoria.descartes == {"registrar": 3}  # el tipo, no el alimento
    assert m.hacer(tipo="consultar_alimentos", texto="arroz") == []
    m.asistente.usar("agregar_item", "registrar:arroz")
    assert m.memoria.descartes == {}


def test_lo_usado_no_se_anuncia(m):
    m.memoria = AjustesAsistente(descubiertas=["importar", "foto"])
    assert m.turno(charla()) == []


def test_desactivado_solo_queda_lo_que_pidio(m):
    m.objetivos().activo = False
    assert m.turno(charla()) == []
    assert m.hacer(tipo="sugerir")
    assert m.asistente.bienvenida(HOY, 13)["proactiva"] is None


# --- botones que escriben ---------------------------------------------------
@pytest.mark.parametrize("op", [
    {"tipo": "agregar_item", "alimento_id": "arroz", "cantidad": 150},
    {"tipo": "agregar_receta", "receta_id": "r", "cantidad": 1},
])
def test_escribir_pide_confirmacion(m, op):
    m.vault.write_recetas([Receta(id="r", nombre="R", rendimiento_porciones=1,
                                  ingredientes=[IngredienteReceta(alimento_id="arroz", cantidad=100)])])
    r = m.servicio.ejecutar_accion(op, HOY)
    assert r.requiere_confirmacion and "kcal" in r.confirmacion and not r.cambio
    assert m.servicio.registro(HOY).items == []
    assert m.servicio.ejecutar(r.operacion, m.servicio.registro(HOY), confirmado=True).cambio
    assert len(m.servicio.registro(HOY).items) == 1


@pytest.mark.parametrize("op", [
    {"tipo": "eliminar_item", "indice": 1},
    {"tipo": "alta_alimento", "nombre": "X"},
    {"tipo": "registrar_actividad", "pasos": 100},
])
def test_un_boton_no_lanza_otras_operaciones(m, op):
    with pytest.raises(ValueError):
        m.servicio.ejecutar_accion(op, HOY)


def test_un_boton_no_salta_la_configuracion(tmp_path):
    m = Montaje(tmp_path, ia=False, estado=Estado())
    with pytest.raises(ValueError, match="no está disponible"):
        m.servicio.ejecutar_accion({"tipo": "buscar_receta_web", "consulta": "ceviche"}, HOY)


# --- bienvenida -------------------------------------------------------------
def test_bienvenida_tres_ejemplos_y_lo_nuevo_primero(m):
    m.objetivos()
    ejemplos = m.asistente.bienvenida(HOY, 13)["ejemplos"]
    assert len(ejemplos) == 3 and ejemplos[0].mensaje.startswith("Almorcé")
    m.memoria = AjustesAsistente(descubiertas=["importar", "foto"])
    assert not {"importar", "foto"} & {a.capacidad for a in m.asistente.bienvenida(HOY, 13)["ejemplos"]}


def test_bienvenida_sin_ia_solo_ofrece_lo_que_funciona(tmp_path):
    m = Montaje(tmp_path, ia=False, estado=Estado(alimentos=True))
    assert [a.capacidad for a in m.asistente.bienvenida(HOY, 9)["ejemplos"]] == ["objetivos", "consultar_totales"]


def test_bienvenida_omitida(m):
    m.memoria = AjustesAsistente(ejemplos=False)
    assert m.asistente.bienvenida(HOY, 9)["ejemplos"] == []


def test_constructores():
    assert decir("Hola").capacidad == "conversar" and ir_a("foto", "Foto").destino == "foto"
