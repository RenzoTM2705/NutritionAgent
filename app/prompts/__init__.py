"""Prompts versionados, separados de la lógica.

Cada archivo ``.md`` empieza por ``<!-- version: N -->``. Sube el número al
cambiar el texto: el evaluador (tools/eval) lo guarda junto a los resultados
para poder comparar.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).resolve().parent
_CABECERA = re.compile(r"\A<!-- version: (\d+) -->\n")


@lru_cache(maxsize=None)
def _leer(nombre: str) -> tuple[int, str]:
    crudo = (_DIR / f"{nombre}.md").read_text(encoding="utf-8")
    m = _CABECERA.match(crudo)
    if m is None:
        raise ValueError(f"El prompt {nombre!r} no indica su versión.")
    return int(m.group(1)), crudo[m.end() :].removesuffix("\n")


def cargar_prompt(nombre: str) -> str:
    return _leer(nombre)[1]


def version_prompt(nombre: str) -> int:
    return _leer(nombre)[0]
