"""Guardarraíl de tema: el agente solo investiga sobre su propósito.

El intérprete ya clasifica cada mensaje (las preguntas fuera de tema deben
salir como «responder»), pero un modelo pequeño puede equivocarse. Antes de
gastar una búsqueda web, este filtro sin IA comprueba que la consulta no
sea claramente de otro tema. Es deliberadamente conservador: solo bloquea
si aparece un tema ajeno y ninguna palabra de alimentación o salud.
"""

from __future__ import annotations

import re

from app.agent.investigacion import normalizar

MENSAJE_FUERA_DE_TEMA = (
    "Solo puedo ayudarte con tu alimentación, nutrición, actividad física y el "
    "uso de NutritionAgent. Pregúntame, por ejemplo, por las proteínas de un "
    "alimento o una receta para tu objetivo."
)

_AJENOS = (
    "politica", "elecciones", "presidente", "partido politico", "gobierno",
    "futbol", "partido de", "mundial", "liga", "goles",
    "programacion", "programar", "codigo", "python", "javascript", "html",
    "bitcoin", "criptomoneda", "cripto", "bolsa de valores", "acciones de",
    "pelicula", "serie de", "videojuego", "juego de", "cancion", "letra de",
    "chiste", "horoscopo", "tarot", "clima de", "pronostico del tiempo",
    "historia de roma", "guerra", "celebridad", "famoso", "novela",
    "matematicas", "ecuacion", "tarea de", "examen de", "traduce",
    "hackear", "contrasena", "impuestos", "hipoteca", "seguro de",
)

_PROPIOS = (
    "come", "comi", "bebe", "tomar", "aliment", "nutri", "dieta", "caloria", "kcal",
    "proteina", "grasa", "carbohidrat", "azucar", "fibra", "vitamina",
    "mineral", "hierro", "calcio", "sodio", "receta", "ingrediente", "cocin",
    "desayun", "almuerz", "cena", "merienda", "snack", "bebida", "agua",
    "hidrat", "ayuno", "peso", "musculo", "masa", "grasa corporal", "deporte",
    "ejercicio", "entren", "gimnasio", "correr", "pasos", "sueno", "salud",
    "digest", "intestin", "alergi", "intoleran", "gluten", "lactosa",
    "vegano", "vegetarian", "suplement", "creatina", "cafeina", "fruta",
    "verdura", "carne", "pescado", "huevo", "leche", "arroz", "pan", "legumbre",
    "porcion", "racion", "macro", "metabolismo", "colesterol", "glucosa",
    "diabet", "presion arterial", "embaraz", "lactancia", "nutritionagent",
)


def _contiene(texto: str, terminos: tuple[str, ...], *, palabra: bool) -> bool:
    fin = r"\b" if palabra else ""
    return any(re.search(rf"\b{re.escape(t)}{fin}", texto) for t in terminos)


def fuera_de_tema(texto: str) -> bool:
    """True si la consulta es claramente ajena a la alimentación y la salud."""
    limpio = normalizar(texto)
    if not limpio:
        return False
    # Temas ajenos: palabra completa. Propios: raíz («proteína», «proteínas»).
    return _contiene(limpio, _AJENOS, palabra=True) and not _contiene(
        limpio, _PROPIOS, palabra=False
    )
