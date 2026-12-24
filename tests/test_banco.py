"""El banco de evaluación es válido y las respuestas grabadas siguen sirviendo.

Reproduce sin red lo que contestó el modelo real: detecta cambios en la
validación de operaciones que romperían respuestas que antes funcionaban.
"""

from __future__ import annotations

import json
from typing import get_args

import pytest

from app.agent.operations import Operacion
from tools.eval import evaluar

# Fallos conocidos del modelo grabado; se documentan en docs/EVALUACION.md.
FALLOS_CONOCIDOS: set[str] = set()
GRABADAS = json.loads((evaluar.GRABACIONES / "intencion.json").read_text(encoding="utf-8"))["respuestas"]


def _tipos_validos() -> set[str]:
    union = get_args(Operacion)
    clases = get_args(union[0]) or union
    return {get_args(c.model_fields["tipo"].annotation)[0] for c in clases if hasattr(c, "model_fields")}


@pytest.mark.parametrize("etapa", ["intencion", "investigacion"])
def test_ids_unicos(etapa: str):
    ids = [c["id"] for c in evaluar.cargar(etapa)]
    assert len(ids) == len(set(ids))


def test_el_banco_solo_espera_operaciones_que_existen():
    validos = _tipos_validos()
    assert validos
    for caso in evaluar.cargar("intencion"):
        assert set(caso["tipos"]) <= validos, caso["id"]


def test_las_respuestas_grabadas_se_interpretan_bien():
    filas = evaluar.evaluar_intencion(evaluar.Grabado(GRABADAS), evaluar.cargar("intencion"))
    fallos = {f["id"]: f["detalle"] for f in filas if f["fallo"]}
    assert set(fallos) == FALLOS_CONOCIDOS, fallos
