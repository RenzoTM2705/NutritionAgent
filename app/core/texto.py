"""Comparación de nombres en español: sin tildes, plurales ni palabras vacías."""

from __future__ import annotations

import re
import unicodedata

VACIAS = frozenset(
    {"de", "del", "la", "el", "los", "las", "en", "con", "y", "a", "al", "o", "un", "una", "por", "para"}
)


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples (para comparar nombres)."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[^\w\s]", " ", sin_tildes.casefold()).split())


def singular(palabra: str) -> str:
    if palabra.endswith("es") and len(palabra) > 4:
        return palabra[:-2]
    if palabra.endswith("s") and len(palabra) > 3:
        return palabra[:-1]
    return palabra


def raices(texto: str) -> set[str]:
    """Palabras significativas en singular aproximado.

    «tomates» y «tomate» deben coincidir, así que también se quita la «e»
    final que deja el plural en «-es».
    """
    salida = set()
    for p in normalizar(texto).split():
        if p in VACIAS:
            continue
        s = singular(p)
        salida.add(s[:-1] if len(s) > 4 and s.endswith("e") else s)
    return salida
