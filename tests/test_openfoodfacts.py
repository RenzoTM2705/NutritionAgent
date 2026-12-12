"""Pruebas del cliente de Open Food Facts (sin red: sesión simulada)."""

from __future__ import annotations

import pytest
import requests

from app.search.openfoodfacts import (
    URL_BUSCADOR,
    URL_CLASICA,
    BusquedaError,
    buscar_en_open_food_facts,
)


class _Resp:
    def __init__(self, data, status=200):
        self._data = data
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")

    def json(self):
        return self._data


class _Sesion:
    """Devuelve una respuesta por URL y registra las llamadas."""

    def __init__(self, respuestas):
        self.respuestas = respuestas
        self.llamadas = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.llamadas.append((url, params, headers))
        r = self.respuestas[url]
        if isinstance(r, Exception):
            raise r
        return r


def _hit(nombre, kcal=None, **extra):
    nutr = {} if kcal is None else {"energy-kcal_100g": kcal}
    nutr.update(extra.pop("nutriments", {}))
    return {"product_name": nombre, "nutriments": nutr, **extra}


def test_convierte_hits_del_buscador():
    sesion = _Sesion(
        {
            URL_BUSCADOR: _Resp(
                {
                    "hits": [
                        _hit(
                            "Quinua",
                            363,
                            brands=["xx:behappy"],
                            code="123",
                            nutriments={
                                "proteins_100g": 12.2,
                                "fat_100g": "5.8",
                                "carbohydrates_100g": 64,
                            },
                        )
                    ]
                }
            )
        }
    )
    [c] = buscar_en_open_food_facts("quinua", session=sesion)
    assert c.nombre == "Quinua"
    assert c.marca == "behappy"
    assert c.unidad_base == "g"
    assert c.kcal_por_100 == 363
    assert c.proteina_g_por_100 == 12.2
    assert c.grasa_g_por_100 == 5.8
    assert c.carbo_g_por_100 == 64
    assert c.url.endswith("/product/123")
    assert "behappy" in c.notas() and "123" in c.notas()
    # Solo se envía el texto buscado y un User-Agent genérico.
    url, params, headers = sesion.llamadas[0]
    assert params["q"] == "quinua"
    assert headers["User-Agent"].startswith("NutricionAgent/")


def test_descarta_sin_kcal_duplicados_y_valores_fuera_de_rango():
    sesion = _Sesion(
        {
            URL_BUSCADOR: _Resp(
                {
                    "hits": [
                        _hit("Sin kcal"),
                        _hit(""),
                        _hit("Avena", 370),
                        _hit("avena", 370),  # duplicado
                        _hit("Rara", 99999),  # fuera de rango -> sin kcal
                        _hit("Avena", 380, nutriments={"proteins_100g": -1}),
                    ]
                }
            )
        }
    )
    res = buscar_en_open_food_facts("avena", session=sesion)
    assert [(c.nombre, c.kcal_por_100) for c in res] == [("Avena", 370), ("Avena", 380)]
    assert res[1].proteina_g_por_100 is None  # negativo: desconocido, no 0


def test_usa_kj_si_no_hay_kcal_y_ml_para_bebidas():
    sesion = _Sesion(
        {
            URL_BUSCADOR: _Resp(
                {
                    "hits": [
                        _hit(
                            "Inca Kola",
                            product_quantity_unit="ml",
                            nutriments={"energy-kj_100g": 176},
                        )
                    ]
                }
            )
        }
    )
    [c] = buscar_en_open_food_facts("inca kola", session=sesion)
    assert c.unidad_base == "ml"
    assert c.kcal_por_100 == pytest.approx(176 / 4.184)


def test_si_falla_el_buscador_usa_el_clasico():
    sesion = _Sesion(
        {
            URL_BUSCADOR: requests.ConnectionError("caído"),
            URL_CLASICA: _Resp(
                {"products": [_hit("Arroz", 130, brands="Costeño, Otro")]}
            ),
        }
    )
    [c] = buscar_en_open_food_facts("arroz", session=sesion)
    assert c.marca == "Costeño"
    assert [u for u, _, _ in sesion.llamadas] == [URL_BUSCADOR, URL_CLASICA]


def test_si_fallan_los_dos_lanza_error_legible():
    sesion = _Sesion(
        {
            URL_BUSCADOR: _Resp({}, status=503),
            URL_CLASICA: requests.Timeout("lento"),
        }
    )
    with pytest.raises(BusquedaError, match="conexión"):
        buscar_en_open_food_facts("arroz", session=sesion)


def test_consulta_vacia():
    with pytest.raises(BusquedaError):
        buscar_en_open_food_facts("   ", session=_Sesion({}))
