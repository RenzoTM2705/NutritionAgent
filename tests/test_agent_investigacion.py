"""Investigación web, recetas de la web, sugerencias y guardarraíl de tema.

Sin red: la búsqueda (Tavily) y el proveedor de IA son falsos.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.agent.investigacion import buscar_receta_web, emparejar_alimento
from app.agent.operations import (
    BuscarRecetaWebOp,
    InvestigarOp,
    SugerirOp,
    validar_operacion,
)
from app.agent.tema import MENSAJE_FUERA_DE_TEMA, fuera_de_tema
from app.core.sugerencias import sugerir
from app.models.domain import (
    Alimento,
    IngredienteReceta,
    ItemComida,
    Objetivos,
    Receta,
    RegistroDiario,
    Unidad,
)
from app.research.citas import cifras_sin_respaldo
from app.research.motor import investigar
from app.search import BuscadorAlimentos, BusquedaError, OpcionesBusqueda
from app.services.agent_service import AgentService
from app.storage.vault import Vault

HOY = date(2026, 12, 6)

PAGINAS = [
    {
        "url": "https://www.ejemplo-salud.org/proteina",
        "titulo": "Cuánta proteína necesitas",
        "contenido": "Los adultos activos necesitan entre 1,6 y 2,2 g de proteína por kg de peso al día.",
    },
    {
        "url": "https://nutricion.example.com/guia",
        "titulo": "Guía de proteínas",
        "contenido": "La ingesta mínima recomendada es de 0,8 g por kg de peso corporal.",
    },
]

RECETA_PAGINA = [
    {
        "url": "https://www.recetas.example/bowl-pollo",
        "titulo": "Bowl de pollo y arroz",
        "contenido": (
            "Bowl de pollo para 2 porciones. Ingredientes: 300 g de pechuga de pollo, "
            "200 g de arroz blanco cocido, 1 taza de espinaca, 2 huevos. "
            "Preparación: cocina el pollo a la plancha y sirve sobre el arroz."
        ),
    }
]


class _Proveedor:
    model = "falso"

    def __init__(self, *respuestas: dict[str, Any]) -> None:
        self.respuestas = [json.dumps(r) for r in respuestas]
        self.prompts: list[str] = []

    def generate(self, prompt: str, **_: Any) -> str:
        self.prompts.append(prompt)
        return self.respuestas.pop(0)


class _Busqueda:
    def __init__(self, paginas: list[dict[str, str]]) -> None:
        self.paginas = paginas
        self.llamadas: list[tuple[str, str]] = []

    def __call__(self, consulta: str, api_key: str, *, sufijo: str = "", profundo: bool = False) -> list[dict[str, str]]:
        self.llamadas.append((consulta, sufijo))
        return list(self.paginas)


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    data = tmp_path / "vault"
    data.mkdir()
    v = Vault(data, tmp_path / "backups", root_for_backup=tmp_path)
    v.add_alimento(
        Alimento(
            id="pechuga_de_pollo",
            nombre="Pechuga de pollo",
            kcal_por_100=165.0,
            proteina_g_por_100=31.0,
            grasa_g_por_100=3.6,
            carbo_g_por_100=0.0,
        )
    )
    v.add_alimento(
        Alimento(
            id="arroz",
            nombre="Arroz blanco cocido",
            kcal_por_100=130.0,
            proteina_g_por_100=2.7,
            grasa_g_por_100=0.3,
            carbo_g_por_100=28.0,
        )
    )
    v.add_alimento(
        Alimento(
            id="huevo",
            nombre="Huevo",
            kcal_por_100=143.0,
            proteina_g_por_100=12.6,
            grasa_g_por_100=9.5,
            carbo_g_por_100=0.7,
            peso_referencia_g=50.0,
        )
    )
    return v


# --- preguntas con fuentes ---
def test_cifras_sin_respaldo_ignora_citas_y_digitos_sueltos():
    textos = [PAGINAS[0]["contenido"]]
    assert cifras_sin_respaldo("Entre 1,6 y 2,2 g por kg [1]. Toma 3 comidas.", textos) == []
    assert cifras_sin_respaldo("Hasta 3,5 g por kg [1].", textos) == ["3,5"]


def test_investigar_cita_fuentes_y_avisa_cifras_no_verificadas():
    proveedor = _Proveedor(
        {"respuesta": "Se recomiendan 1,6 a 2,2 g/kg [1]; el mínimo es 0,8 g/kg [2]. Algunos dicen 3,5 g/kg [7]."}
    )
    busqueda = _Busqueda(PAGINAS)
    datos = investigar("¿cuánta proteína necesito?", api_key="k", proveedor=proveedor, buscar=busqueda)

    assert busqueda.llamadas[0][0] == "¿cuánta proteína necesito?"
    assert "[7]" not in datos["respuesta"]  # cita a una fuente inexistente
    assert "[1]" in datos["respuesta"] and "[2]" in datos["respuesta"]
    assert [f["host"] for f in datos["fuentes"]] == ["ejemplo-salud.org", "nutricion.example.com"]
    assert any("3,5" in a for a in datos["avisos"])


def test_investigar_sin_clave_no_busca():
    busqueda = _Busqueda(PAGINAS)
    with pytest.raises(BusquedaError, match="Tavily"):
        investigar("¿es buena la avena?", api_key="", proveedor=_Proveedor(), buscar=busqueda, literatura={})
    assert busqueda.llamadas == []


def test_investigar_sin_resultados():
    datos = investigar("pregunta rara", api_key="k", proveedor=_Proveedor(), buscar=_Busqueda([]))
    assert datos["fuentes"] == []
    assert "No encontré" in datos["respuesta"]


# --- recetas ---
def test_emparejar_alimento(vault: Vault):
    alimentos = vault.read_alimentos()
    assert emparejar_alimento("pechuga de pollo", alimentos).id == "pechuga_de_pollo"
    assert emparejar_alimento("Arroz", alimentos).id == "arroz"
    assert emparejar_alimento("huevos", alimentos).id == "huevo"
    assert emparejar_alimento("espinaca", alimentos) is None


def test_buscar_receta_verifica_cantidades_y_empareja(vault: Vault):
    proveedor = _Proveedor(
        {
            "fuente": 1,
            "nombre": "Bowl de pollo y arroz",
            "porciones": 2,
            "ingredientes": [
                {"nombre": "pechuga de pollo", "cantidad": 300, "unidad": "g", "texto": "300 g de pechuga"},
                {"nombre": "arroz blanco", "cantidad": 250, "unidad": "g", "texto": "200 g de arroz"},
                {"nombre": "espinaca", "cantidad": None, "unidad": None, "texto": "1 taza de espinaca"},
                {"nombre": "huevos", "cantidad": 2, "unidad": "unidad", "texto": "2 huevos"},
            ],
            "pasos": ["Cocina el pollo", "Sirve sobre el arroz"],
        }
    )
    datos = buscar_receta_web(
        "bowl de pollo",
        api_key="k",
        proveedor=proveedor,
        alimentos=vault.read_alimentos(),
        buscar=_Busqueda(RECETA_PAGINA),
    )
    receta = datos["receta"]
    por_nombre = {g["nombre"]: g for g in receta["ingredientes"]}
    assert receta["porciones"] == 2
    assert por_nombre["pechuga de pollo"]["cantidad"] == 300
    assert por_nombre["pechuga de pollo"]["alimento_id"] == "pechuga_de_pollo"
    # 250 no está en la página: la cantidad se descarta.
    assert por_nombre["arroz blanco"]["cantidad"] is None
    assert por_nombre["espinaca"]["alimento_id"] is None
    # Huevo tiene peso por unidad: se acepta «2 unidades».
    assert por_nombre["huevos"]["unidad"] == "unidad"
    assert receta["fuente"] == "recetas.example"
    assert any("sin cantidad" in a for a in datos["avisos"])


# --- guardarraíl ---
@pytest.mark.parametrize(
    "texto",
    ["quién ganó el partido de fútbol", "explícame python", "precio del bitcoin hoy"],
)
def test_fuera_de_tema(texto: str):
    assert fuera_de_tema(texto)


@pytest.mark.parametrize(
    "texto",
    [
        "¿la creatina es segura?",
        "qué comen los futbolistas antes de un partido de fútbol",
        "receta de ceviche",
        "¿cuánta proteína necesito?",
    ],
)
def test_dentro_de_tema(texto: str):
    assert not fuera_de_tema(texto)


# --- sugerencias ---
def test_sugerir_sin_objetivos(vault: Vault):
    datos = sugerir(vault, RegistroDiario(fecha=HOY))
    assert datos["proactiva"] is False
    assert "objetivos" in datos["mensaje"]


def test_sugerir_prioriza_el_macro_que_falta(vault: Vault):
    vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=150, carbohidratos_g=200))
    reg = RegistroDiario(
        fecha=HOY,
        items=[ItemComida(alimento_id="arroz", cantidad=500, unidad=Unidad.G)],
    )
    datos = sugerir(vault, reg)
    assert datos["proactiva"] is True
    assert "proteína" in datos["mensaje"]
    assert datos["acciones"][0]["operacion"]["alimento_id"] == "pechuga_de_pollo"
    assert "pechuga de pollo" in datos["acciones"][0]["etiqueta"].lower()
    # 150 - 13,5 g de proteína pendientes, limitado a una ración de 250 g.
    assert "250 g de Pechuga de pollo" in datos["mensaje"]


def test_sugerir_objetivo_cubierto(vault: Vault):
    vault.write_objetivos(Objetivos(kcal_diarias=600))
    reg = RegistroDiario(
        fecha=HOY,
        items=[ItemComida(alimento_id="arroz", cantidad=500, unidad=Unidad.G)],
    )
    datos = sugerir(vault, reg)
    assert datos["proactiva"] is False
    assert "cubriste" in datos["mensaje"]


def test_sugerir_incluye_receta_que_cabe(vault: Vault):
    vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=150))
    vault.write_recetas(
        [
            Receta(
                id="pollo_arroz",
                nombre="Pollo con arroz",
                ingredientes=[
                    IngredienteReceta(alimento_id="pechuga_de_pollo", cantidad=200),
                    IngredienteReceta(alimento_id="arroz", cantidad=150),
                ],
                rendimiento_porciones=1,
            )
        ]
    )
    datos = sugerir(vault, RegistroDiario(fecha=HOY))
    assert "Registrar 1 porción de Pollo con arroz" in [a["etiqueta"] for a in datos["acciones"][:3]]
    assert "Pollo con arroz" in datos["mensaje"]


# --- operaciones y servicio ---
def test_validar_operaciones_nuevas():
    assert isinstance(validar_operacion({"tipo": "investigar", "pregunta": "¿qué es la fibra?"}), InvestigarOp)
    assert isinstance(validar_operacion({"tipo": "buscar_receta_web", "consulta": "ceviche"}), BuscarRecetaWebOp)
    assert isinstance(validar_operacion({"tipo": "sugerir"}), SugerirOp)


def _servicio(vault: Vault, proveedor: Any, paginas: list[dict[str, str]]) -> tuple[AgentService, _Busqueda]:
    busqueda = _Busqueda(paginas)
    buscador = BuscadorAlimentos(proveedor=proveedor, clave=lambda s: "k" if s == "tavily" else None)
    servicio = AgentService(vault, proveedor, hoy=lambda: HOY, buscador=buscador, buscar_web=busqueda)
    return servicio, busqueda


def test_servicio_rechaza_fuera_de_tema_sin_buscar(vault: Vault):
    servicio, busqueda = _servicio(vault, _Proveedor(), PAGINAS)
    r = servicio.ejecutar(InvestigarOp(tipo="investigar", pregunta="quién ganó el partido de fútbol"))
    assert r.mensaje == MENSAJE_FUERA_DE_TEMA
    assert busqueda.llamadas == []


def test_servicio_investigar_devuelve_fuentes(vault: Vault):
    servicio, _ = _servicio(vault, _Proveedor({"respuesta": "Entre 1,6 y 2,2 g/kg [1]."}), PAGINAS)
    r = servicio.ejecutar(InvestigarOp(tipo="investigar", pregunta="¿cuánta proteína necesito?"))
    assert r.error is None
    assert r.mensaje.startswith("Entre 1,6")
    # Solo se enlaza la fuente que sostiene la respuesta, no todas las leídas.
    assert [f["url"] for f in r.datos["fuentes"]] == [PAGINAS[0]["url"]]
    assert r.datos["investigacion"] is True


def test_servicio_sin_clave_ni_literatura_avisa(vault: Vault):
    buscador = BuscadorAlimentos(
        proveedor=_Proveedor(), clave=lambda s: None, opciones=lambda: OpcionesBusqueda(literatura=False)
    )
    servicio = AgentService(vault, _Proveedor(), hoy=lambda: HOY, buscador=buscador, buscar_web=_Busqueda(PAGINAS))
    r = servicio.ejecutar(InvestigarOp(tipo="investigar", pregunta="¿qué es la fibra?"))
    assert r.error == "busqueda"
    assert "Tavily" in r.mensaje


def test_servicio_receta_calcula_kcal_si_todo_cuadra(vault: Vault):
    proveedor = _Proveedor(
        {
            "fuente": 1,
            "nombre": "Bowl de pollo",
            "porciones": 2,
            "ingredientes": [
                {"nombre": "pechuga de pollo", "cantidad": 300, "unidad": "g"},
                {"nombre": "arroz", "cantidad": 200, "unidad": "g"},
            ],
            "pasos": ["Cocina", "Sirve"],
        }
    )
    servicio, _ = _servicio(vault, proveedor, RECETA_PAGINA)
    r = servicio.ejecutar(BuscarRecetaWebOp(tipo="buscar_receta_web", consulta="bowl de pollo"))
    receta = r.datos["receta"]
    # (300·1,65 + 200·1,30) / 2 = 377,5
    assert receta["kcal_porcion"] == pytest.approx(377.5)
    assert "1. Cocina" in r.mensaje
    assert r.datos["fuentes"][0]["url"] == RECETA_PAGINA[0]["url"]


def test_servicio_sugerir(vault: Vault):
    vault.write_objetivos(Objetivos(kcal_diarias=2000, proteina_g=150))
    servicio, _ = _servicio(vault, _Proveedor(), [])
    r = servicio.ejecutar(SugerirOp(tipo="sugerir"))
    assert "Te faltan" in r.mensaje
    assert r.datos["acciones"]


class _ProveedorGemini(_Proveedor):
    admite_url_context = True

    def __init__(self, *respuestas: dict[str, Any], falla: bool = False, leidas: int = 2) -> None:
        super().__init__(*respuestas)
        self.falla = falla
        self.leidas = leidas
        self.prompts_url: list[str] = []

    def leer_urls(self, prompt: str, **_: Any) -> tuple[str, dict[str, str]]:
        self.prompts_url.append(prompt)
        if self.falla:
            raise RuntimeError("sin cuota")
        estados = {p["url"]: ("URL_RETRIEVAL_STATUS_SUCCESS" if i < self.leidas else "URL_RETRIEVAL_STATUS_ERROR") for i, p in enumerate(PAGINAS)}
        return self.respuestas.pop(0), estados


def test_con_gemini_lee_las_paginas_completas_con_url_context():
    prov = _ProveedorGemini({"respuesta": "Entre 1,6 y 2,2 g por kg [1]."}, leidas=1)
    datos = investigar("¿cuánta proteína?", api_key="k", proveedor=prov, buscar=_Busqueda(PAGINAS))
    assert prov.prompts == []  # no pasó por el chat normal
    assert PAGINAS[0]["url"] in prov.prompts_url[0]
    assert "[1]" in datos["respuesta"]
    assert any("1 de 2" in a for a in datos["avisos"])


def test_si_url_context_falla_responde_con_el_texto_de_la_busqueda():
    prov = _ProveedorGemini({"respuesta": "Entre 1,6 y 2,2 g por kg [1]."}, falla=True)
    datos = investigar("¿cuánta proteína?", api_key="k", proveedor=prov, buscar=_Busqueda(PAGINAS))
    assert len(prov.prompts) == 1
    assert "[1]" in datos["respuesta"]


def test_las_cifras_se_comprueban_contra_la_pagina_completa():
    paginas = [dict(PAGINAS[0], texto="Texto completo: los deportistas llegan a 2,7 g por kg.")]
    prov = _Proveedor({"respuesta": "Los deportistas llegan a 2,7 g por kg [1]."})
    datos = investigar("¿proteína deportistas?", api_key="k", proveedor=prov, buscar=_Busqueda(paginas))
    assert not any("cifras" in a for a in datos["avisos"])
    assert "Texto completo" in prov.prompts[0]


def test_las_citas_agrupadas_se_separan():
    prov = _Proveedor({"respuesta": "Entre 1,6 y 2,2 g por kg [1, 2] y 0,8 g [1-2]."})
    datos = investigar("¿proteína?", api_key="k", proveedor=prov, buscar=_Busqueda(PAGINAS))
    assert "[1][2] y 0,8 g [1][2]." in datos["respuesta"]
