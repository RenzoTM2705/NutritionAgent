"""Comprobación de citas y cifras contra el texto de las fuentes.

Una cita solo vale si apunta a una fuente recuperada, y una cifra, si está
escrita en la fuente que cita su propia frase.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CITA = re.compile(r"\[(\d{1,2})\]")
_AGRUPADA = re.compile(r"\[(\d{1,2}(?:\s*[,;–-]\s*\d{1,2})+)\]")
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
_MILES = re.compile(r"^\d{1,3}(?:[.,]\d{3})+$")
_ESPACIO_MILES = re.compile(r"(?<=\d)[\s\u00a0\u2009\u202f](?=\d{3}\b)")
_FIN_FRASE = re.compile(r"(?<=[.!?\]])\s+(?=[^\s\[a-z])|\n+")

_UNIDADES = {
    p: i
    for i, p in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen".split()
    )
}
_DECENAS = {p: 10 * i for i, p in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_PALABRA = re.compile(
    rf"\b(?:({'|'.join(_DECENAS)})(?:[\s-]({'|'.join(list(_UNIDADES)[1:10])}))?|({'|'.join(_UNIDADES)}))\b", re.I
)


def separar_citas(texto: str) -> str:
    """«[1, 2, 3]» o «[1-3]» → «[1][2][3]»: la interfaz enlaza cada [n]."""

    def cambiar(m: re.Match[str]) -> str:
        salida: list[int] = []
        for parte in re.split(r"\s*[,;]\s*", m.group(1)):
            rango = re.split(r"\s*[–-]\s*", parte)
            if len(rango) == 2 and int(rango[0]) < int(rango[1]) <= int(rango[0]) + 10:
                salida.extend(range(int(rango[0]), int(rango[1]) + 1))
            else:
                salida.extend(int(x) for x in rango)
        return "".join(f"[{n}]" for n in dict.fromkeys(salida))

    return _AGRUPADA.sub(cambiar, texto)


def quitar_citas_falsas(texto: str, total: int) -> str:
    return CITA.sub(lambda m: m.group(0) if 1 <= int(m.group(1)) <= total else "", texto)


# --- cifras ---
def _valores(token: str) -> set[float]:
    """Lecturas posibles: «1.500» puede ser 1500 o 1,5 según el idioma."""
    salida: set[float] = set()
    if _MILES.match(token):
        salida.add(float(re.sub(r"[.,]", "", token)))
    if len(re.findall(r"[.,]", token)) <= 1:
        salida.add(float(token.replace(",", ".")))
    elif not salida:
        entero, _, decimal = token.rpartition(token[-3] if token[-3] in ".," else ".")
        try:
            salida.add(float(re.sub(r"[.,]", "", entero or token) + "." + (decimal or "0")))
        except ValueError:
            pass
    return salida


def _cifras(texto: str) -> list[str]:
    return _NUMERO.findall(_ESPACIO_MILES.sub("", texto))


def valores_en(texto: str) -> set[float]:
    """Todos los números del texto, también los escritos en inglés («twenty-one»)."""
    salida: set[float] = set()
    for token in _cifras(texto):
        salida |= _valores(token)
    for m in _PALABRA.finditer(texto):
        decena, unidad, suelta = (g.lower() if g else None for g in m.groups())
        salida.add(float(_UNIDADES[suelta] if suelta else _DECENAS[decena] + (_UNIDADES[unidad] if unidad else 0)))
    return salida


def _comprobables(texto: str) -> list[str]:
    """Cifras que importan: se ignoran citas y enteros de un dígito («3 comidas»)."""
    tokens = _cifras(CITA.sub(" ", texto))
    return [t for t in tokens if not (t.isdigit() and int(t) < 10)]


def cifras_sin_respaldo(respuesta: str, textos: list[str]) -> list[str]:
    """Cifras de la respuesta que no aparecen en ninguno de los textos."""
    disponibles: set[float] = set().union(*(valores_en(t) for t in textos)) if textos else set()
    return list(dict.fromkeys(t for t in _comprobables(respuesta) if not _valores(t) & disponibles))


def frases(texto: str) -> list[str]:
    """Frases con su puntuación; una cita suelta se une a la frase anterior."""
    salida: list[str] = []
    inicio = 0
    cortes = [(m.start(), m.end()) for m in _FIN_FRASE.finditer(texto)] + [(len(texto), len(texto))]
    for fin, siguiente in cortes:
        trozo = texto[inicio:siguiente]
        inicio = siguiente
        if not trozo:
            continue
        if salida and not CITA.sub("", trozo).strip(" .\n"):
            salida[-1] += trozo
        else:
            salida.append(trozo)
    return salida


@dataclass
class Revision:
    texto: str
    inventadas: list[str] = field(default_factory=list)  # en ninguna fuente
    mal_citadas: list[str] = field(default_factory=list)  # en otra fuente, no en la citada

    @property
    def limpia(self) -> bool:
        return not self.inventadas and not self.mal_citadas


def revisar(respuesta: str, textos: list[str]) -> Revision:
    """Contrasta cada frase con las fuentes que cita (o con todas si no cita)."""
    por_fuente = [valores_en(t) for t in textos]
    todas: set[float] = set().union(*por_fuente) if por_fuente else set()
    r = Revision(respuesta)
    for frase in frases(respuesta):
        citadas = [int(n) for n in CITA.findall(frase) if 1 <= int(n) <= len(textos)]
        validas = set().union(*(por_fuente[n - 1] for n in citadas)) if citadas else todas
        for token in _comprobables(frase):
            valores = _valores(token)
            if not valores & todas:
                destino = r.inventadas
            elif not valores & validas:
                destino = r.mal_citadas
            else:
                continue
            if token not in destino:
                destino.append(token)
    return r


def quitar_frases(respuesta: str, cifras: list[str]) -> str:
    """Quita las frases con esas cifras. Si no quedara ninguna cita, no toca nada."""
    malas = set(cifras)
    quedan = [f for f in frases(respuesta) if not malas & set(_comprobables(f))]
    limpio = "".join(quedan).strip()
    return limpio if CITA.search(limpio) else respuesta


def renumerar(respuesta: str) -> tuple[str, list[int]]:
    """Deja las citas como 1..n por orden de aparición y devuelve las originales."""
    usadas = list(dict.fromkeys(int(n) for n in CITA.findall(respuesta)))
    nuevo = {n: i for i, n in enumerate(usadas, 1)}
    return CITA.sub(lambda m: f"[{nuevo[int(m.group(1))]}]", respuesta), usadas
