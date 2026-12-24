"""Pruebas del puente de escritorio (métodos que llama React)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.bootstrap import construir_contexto
from app.config import AISettings, OllamaSettings, OpenAICompatSettings, Settings
from app.desktop_api import DesktopApi
from app.providers.openai_compat import OpenAICompatibleClient


def _contexto(tmp_path: Path):
    data = tmp_path / "data" / "vault"
    data.mkdir(parents=True)
    ollama = OllamaSettings()
    openai = OpenAICompatSettings()
    settings = Settings(
        project_root=tmp_path,
        data_dir=data,
        log_level="WARNING",
        ollama=ollama,
        ai=AISettings(proveedor="ninguno", ollama=ollama, openai=openai),
    )
    return construir_contexto(settings)


@pytest.fixture
def api(tmp_path: Path):
    ctx = _contexto(tmp_path)
    yield DesktopApi(ctx)
    ctx.cerrar()


def _ok(respuesta: dict):
    assert respuesta["ok"] is True, respuesta
    return respuesta.get("data")


def test_estado_inicial(api: DesktopApi):
    data = _ok(api.estado())
    assert data["hay_perfil"] is False
    assert data["proveedor"]["proveedor"] == "ninguno"


def test_guardar_y_leer_perfil(api: DesktopApi):
    _ok(
        api.guardar_perfil(
            {
                "nombre": "Renzo",
                "edad": 30,
                "peso_kg": 78.5,
                "altura_cm": 178,
                "sexo": "masculino",
                "objetivo": "perdida_grasa",
            }
        )
    )
    perfil = _ok(api.perfil())
    assert perfil["nombre"] == "Renzo"
    assert perfil["peso_kg"] == 78.5


def test_guardar_objetivos_y_actividad(api: DesktopApi):
    _ok(api.guardar_objetivos({"kcal_diarias": 2200, "proteina_g": 150}))
    _ok(api.guardar_actividad({"pasos_diarios_promedio": 8000}))
    assert _ok(api.objetivos())["kcal_diarias"] == 2200
    assert _ok(api.actividad())["pasos_diarios_promedio"] == 8000


def test_alimento_con_extras_y_columnas(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {
                "id": "arroz",
                "nombre": "Arroz cocido",
                "kcal_por_100": 130,
                "extras": {"codigo_barras": "123"},
            }
        )
    )
    alimentos = _ok(api.alimentos())
    assert alimentos[0]["extras"]["codigo_barras"] == "123"

    columnas = _ok(api.columnas_alimentos())
    assert "codigo_barras" in columnas["extras"]
    assert "nombre" in columnas["base"]


def test_alimento_sin_id_genera_id_y_no_sobrescribe(api: DesktopApi):
    primero = _ok(api.guardar_alimento({"nombre": "Arroz", "kcal_por_100": 130}))
    segundo = _ok(api.guardar_alimento({"nombre": "Arroz", "kcal_por_100": 360}))
    assert primero["id"] == "arroz"
    assert segundo["id"] == "arroz-2"
    kcal = {a["id"]: a["kcal_por_100"] for a in _ok(api.alimentos())}
    assert kcal == {"arroz": 130, "arroz-2": 360}


def test_alimento_con_cantidad_de_referencia_se_guarda_por_100(api: DesktopApi):
    guardado = _ok(
        api.guardar_alimento(
            {
                "nombre": "Galleta",
                "cantidad_referencia": 30,
                "kcal_por_100": 150,
                "proteina_g_por_100": 1.5,
                "grasa_g_por_100": None,
                "carbo_g_por_100": 21,
            }
        )
    )
    assert guardado["kcal_por_100"] == pytest.approx(500)
    assert guardado["proteina_g_por_100"] == pytest.approx(5)
    assert guardado["grasa_g_por_100"] is None
    assert guardado["carbo_g_por_100"] == pytest.approx(70)
    assert "cantidad_referencia" not in guardado


def test_editar_alimento_conserva_campos_que_no_envia_el_formulario(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {
                "id": "yogur",
                "nombre": "Yogur",
                "marca": "Gloria",
                "fuente": "etiqueta",
                "kcal_por_100": 60,
                "extras": {"codigo_barras": "775"},
            }
        )
    )
    editado = _ok(
        api.guardar_alimento(
            {"id": "yogur", "nombre": "Yogur natural", "kcal_por_100": 62, "notas": "sin azúcar"}
        )
    )
    assert editado["id"] == "yogur"
    assert editado["nombre"] == "Yogur natural"
    assert editado["marca"] == "Gloria"
    assert editado["fuente"] == "etiqueta"
    assert editado["extras"] == {"codigo_barras": "775"}
    assert len(_ok(api.alimentos())) == 1


def test_receta_sin_id_genera_id(api: DesktopApi):
    _ok(api.guardar_alimento({"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}))
    receta = {
        "nombre": "Bowl de arroz",
        "ingredientes": [{"alimento_id": "arroz", "cantidad": 100, "unidad": "g"}],
    }
    assert _ok(api.guardar_receta(receta))["id"] == "bowl-de-arroz"
    assert _ok(api.guardar_receta(receta))["id"] == "bowl-de-arroz-2"


def test_agregar_editar_eliminar_item(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}
        )
    )
    anadido = _ok(
        api.agregar_item("arroz", 100, "g", "almuerzo", "2026-12-06")
    )
    assert anadido["resultado"]["cambio"] is True

    resumen = _ok(api.resumen_dia("2026-12-06"))
    assert resumen["total"]["kcal"] == pytest.approx(130)

    _ok(api.editar_item(1, "2026-12-06", 200, "g", "cena"))
    resumen = _ok(api.resumen_dia("2026-12-06"))
    assert resumen["total"]["kcal"] == pytest.approx(260)

    _ok(api.eliminar_item(1, "2026-12-06"))
    assert _ok(api.items("2026-12-06")) == []


def test_eliminar_alimento_avisa_referencias(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}
        )
    )
    _ok(api.agregar_item("arroz", 100, "g", None, "2026-12-06"))
    refs = _ok(api.referencias_alimento("arroz"))
    assert refs[0]["tipo"] == "registro"
    assert refs[0]["fecha"] == "2026-12-06"

    sin_forzar = _ok(api.eliminar_alimento("arroz"))
    assert sin_forzar["eliminado"] is False
    assert sin_forzar["referencias"]
    assert [a["id"] for a in _ok(api.alimentos())] == ["arroz"]

    forzado = _ok(api.eliminar_alimento("arroz", True))
    assert forzado["eliminado"] is True
    assert _ok(api.alimentos()) == []


def test_eliminar_receta_avisa_referencias(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}
        )
    )
    _ok(
        api.guardar_receta(
            {
                "id": "bowl",
                "nombre": "Bowl",
                "ingredientes": [
                    {"alimento_id": "arroz", "cantidad": 100, "unidad": "g"}
                ],
            }
        )
    )
    _ok(api.agregar_receta("bowl", 1, None, "2026-12-06"))
    refs = _ok(api.referencias_receta("bowl"))
    assert refs[0]["tipo"] == "registro"

    sin_forzar = _ok(api.eliminar_receta("bowl"))
    assert sin_forzar["eliminado"] is False
    forzado = _ok(api.eliminar_receta("bowl", True))
    assert forzado["eliminado"] is True

    items = _ok(api.items_crudos("2026-12-06"))
    assert len(items) == 1
    assert items[0]["error"]


def test_items_crudos_calcula_items_validos(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}
        )
    )
    _ok(api.agregar_item("arroz", 100, "g", None, "2026-12-06"))
    items = _ok(api.items_crudos("2026-12-06"))
    assert items[0]["kcal"] == pytest.approx(130)
    assert items[0]["error"] is None


def test_unidad_incompatible_devuelve_error_sin_romper(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}
        )
    )
    respuesta = api.agregar_item("arroz", 100, "ml", None, "2026-12-06")
    assert respuesta["ok"] is False
    assert "densidad" in respuesta["error"].lower()
    assert _ok(api.items("2026-12-06")) == []


def test_receta_y_historial(api: DesktopApi):
    _ok(
        api.guardar_alimento(
            {"id": "arroz", "nombre": "Arroz", "kcal_por_100": 130}
        )
    )
    _ok(
        api.guardar_receta(
            {
                "id": "bowl",
                "nombre": "Bowl de arroz",
                "rendimiento_porciones": 2,
                "ingredientes": [
                    {"alimento_id": "arroz", "cantidad": 200, "unidad": "g"}
                ],
            }
        )
    )
    recetas = _ok(api.recetas())
    assert recetas[0]["id"] == "bowl"

    filas = _ok(api.historial("2026-12-01", "2026-12-03"))
    assert [f["fecha"] for f in filas] == [
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
    ]


def test_guardar_ajustes_persiste_columnas(api: DesktopApi):
    actuales = _ok(api.ajustes())
    actuales["columnas_alimentos"] = ["nombre", "kcal_por_100"]
    actuales["tema"] = "oscuro"
    actuales["aviso_privacidad_aceptado"] = True
    _ok(api.guardar_ajustes(actuales))

    recargados = _ok(api.ajustes())
    assert recargados["columnas_alimentos"] == ["nombre", "kcal_por_100"]
    assert recargados["tema"] == "oscuro"
    assert recargados["aviso_privacidad_aceptado"] is True


def test_ajustes_expone_si_la_clave_es_requerida(api: DesktopApi):
    data = _ok(api.ajustes())
    assert data["api_key_requerida"] is True


def test_probar_proveedor_usa_overrides_sin_guardar(api: DesktopApi):
    data = _ok(
        api.probar_proveedor(
            {
                "proveedor": "openai_compatible",
                "openai": {
                    "base_url": "http://127.0.0.1:9/v1",
                    "model": "local",
                    "requiere_api_key": True,
                    "timeout_s": 2,
                },
                "api_key": "",
            }
        )
    )
    assert data["disponible"] is False
    assert "API Key" in (data["error"] or "")
    # La prueba no debe persistir el proveedor elegido.
    assert _ok(api.ajustes())["proveedor"] == "ninguno"


def test_probar_proveedor_local_sin_clave_no_la_exige(api: DesktopApi):
    data = _ok(
        api.probar_proveedor(
            {
                "proveedor": "openai_compatible",
                "openai": {
                    "base_url": "http://127.0.0.1:9/v1",
                    "model": "local",
                    "requiere_api_key": False,
                    "timeout_s": 2,
                },
            }
        )
    )
    assert data["disponible"] is False
    assert "API Key" not in (data["error"] or "")


def test_listar_modelos_sin_proveedor(api: DesktopApi):
    assert _ok(api.listar_modelos()) == []


def test_probar_proveedor_avisa_modelo_inexistente(api: DesktopApi, monkeypatch):
    monkeypatch.setattr(OpenAICompatibleClient, "ping", lambda self: True)
    monkeypatch.setattr(
        OpenAICompatibleClient, "has_model", lambda self, nombre: False
    )
    data = _ok(
        api.probar_proveedor(
            {
                "proveedor": "openai_compatible",
                "openai": {
                    "base_url": "http://127.0.0.1:9/v1",
                    "model": "Nemotron 3 Ultra",
                    "requiere_api_key": True,
                    "timeout_s": 2,
                },
                "api_key": "sk-test",
            }
        )
    )
    assert data["disponible"] is False
    assert "Conectar" in (data["error"] or "")


def test_detectar_conexion_usa_la_clave_escrita(api: DesktopApi, monkeypatch):
    import app.desktop_api as modulo

    visto: dict[str, str] = {}

    def falso(clave: str, **kwargs):
        visto["clave"] = clave
        visto["base"] = kwargs.get("base_url_actual", "")
        return {
            "proveedor": "openrouter",
            "nombre": "OpenRouter",
            "base_url": "https://openrouter.ai/api/v1",
            "modelos": ["nvidia/nemotron"],
            "modelo": "nvidia/nemotron",
            "aviso": None,
        }

    monkeypatch.setattr(modulo, "detectar_proveedor", falso)

    data = _ok(api.detectar_conexion("sk-or-v1-abc"))
    assert data["proveedor"] == "openrouter"
    assert visto["clave"] == "sk-or-v1-abc"
    assert visto["base"] == "https://api.openai.com/v1"


def test_detectar_conexion_sin_clave_ni_llavero(api: DesktopApi, monkeypatch):
    monkeypatch.setattr("app.desktop_api.leer_api_key", lambda proveedor: None)
    respuesta = api.detectar_conexion("")
    assert respuesta["ok"] is False
    assert "API Key" in respuesta["error"]


def test_reporte_diario_escribe_archivo(api: DesktopApi):
    resultado = _ok(api.reporte_diario("2026-12-06"))
    assert Path(resultado["archivo"]).exists()


def test_fecha_invalida_devuelve_error(api: DesktopApi):
    respuesta = api.resumen_dia("no-es-fecha")
    assert respuesta["ok"] is False


def test_guardar_alimento_rechaza_unidad_base_no_soportada(api: DesktopApi):
    respuesta = api.guardar_alimento(
        {
            "id": "gel",
            "nombre": "Gel",
            "unidad_base": "porcion",
            "kcal_por_100": 100,
        }
    )
    assert respuesta["ok"] is False
    assert "unidad base" in respuesta["error"].lower()
    assert _ok(api.alimentos()) == []


def test_fecha_futura_devuelve_error(api: DesktopApi):
    respuesta = api.resumen_dia("2100-01-01")
    assert respuesta["ok"] is False


def test_sugerencia_proactiva_respeta_el_ajuste(api: DesktopApi):
    _ok(api.guardar_objetivos({"kcal_diarias": 2000, "proteina_g": 150}))
    assert "Te faltan" in _ok(api.bienvenida())["proactiva"]["mensaje"]
    assert _ok(api.guardar_sugerencias_proactivas(False)) == {"sugerencias_proactivas": False}
    assert _ok(api.bienvenida())["proactiva"] is None
    assert _ok(api.ajustes())["sugerencias_proactivas"] is False


def test_accion_de_un_boton_se_confirma_y_continua(api: DesktopApi):
    _ok(api.guardar_alimento({"nombre": "Arroz", "unidad_base": "g", "kcal_por_100": 130}))
    op = {"tipo": "agregar_item", "alimento_id": "arroz", "cantidad": 100, "unidad": "g"}
    r = _ok(api.ejecutar_accion(op))["resultado"]
    assert r["requiere_confirmacion"] and r["acciones"] == []
    assert _ok(api.resumen_dia())["items"] == []
    r = _ok(api.confirmar(r["operacion"]))["resultado"]
    assert r["cambio"] and r["acciones"][0]["destino"] == "objetivos"
    assert len(_ok(api.resumen_dia())["items"]) == 1
    assert api.ejecutar_accion({"tipo": "eliminar_item", "indice": 1})["ok"] is False


def test_lo_que_recuerda_el_asistente_sobrevive_a_otros_ajustes(api: DesktopApi):
    for _ in range(3):
        _ok(api.descartar_sugerencias(["totales"]))
    _ok(api.usar_funcion("historial"))
    _ok(api.guardar_ejemplos_bienvenida(False))
    _ok(api.guardar_ajustes({"proveedor": "ninguno", "tema": "claro"}))
    asistente = api._ctx.ajustes.asistente
    assert (asistente.descartes, asistente.descubiertas, asistente.ejemplos) == ({"totales": 3}, ["historial"], False)
    assert _ok(api.bienvenida())["ejemplos"] == []
    # Volver a activar las sugerencias recupera lo ocultado.
    _ok(api.guardar_sugerencias_proactivas(True))
    assert api._ctx.ajustes.asistente.descartes == {} and _ok(api.bienvenida())["ejemplos"]
    assert api.usar_funcion("inventado")["ok"] is False
