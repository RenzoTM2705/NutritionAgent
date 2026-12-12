"""Pruebas de ids automáticos y conversión a valores por 100."""

from __future__ import annotations

import pytest

from app.core.catalogo import id_unico, por_100, slug


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Arroz blanco cocido", "arroz-blanco-cocido"),
        ("  Plátano  de seda ", "platano-de-seda"),
        ("Piña / ñoquis", "pina-noquis"),
        ("Yogur 2% (Gloria)", "yogur-2-gloria"),
        ("🍎", ""),
    ],
)
def test_slug_igual_que_la_interfaz(texto: str, esperado: str):
    assert slug(texto) == esperado


def test_slug_largo_maximo_sin_guion_final():
    s = slug("a " * 80)
    assert len(s) <= 60
    assert not s.endswith("-")


def test_id_unico_sin_colision():
    assert id_unico("Arroz", []) == "arroz"


def test_id_unico_agrega_sufijo():
    assert id_unico("Arroz", ["arroz"]) == "arroz-2"
    assert id_unico("Arroz", ["arroz", "arroz-2"]) == "arroz-3"


def test_id_unico_usa_respaldo_si_el_nombre_no_deja_nada():
    assert id_unico("🍎", [], respaldo="alimento") == "alimento"
    assert id_unico("🍎", ["alimento"], respaldo="alimento") == "alimento-2"


def test_id_unico_con_sufijo_respeta_largo():
    largo = "x" * 60
    nuevo = id_unico(largo, [largo])
    assert len(nuevo) <= 60
    assert nuevo.endswith("-2")


def test_por_100():
    assert por_100(180.0, 40.0) == pytest.approx(450.0)
    assert por_100(130.0, 100.0) == pytest.approx(130.0)


def test_por_100_conserva_desconocido():
    assert por_100(None, 40.0) is None


def test_por_100_rechaza_cantidad_no_positiva():
    with pytest.raises(ValueError):
        por_100(10.0, 0)
