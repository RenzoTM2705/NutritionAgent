"""Traducción de nombres de alimentos al inglés para USDA FoodData Central.

1. Si hay un proveedor de IA activo, se le pide solo la traducción del
   nombre (nada de valores nutricionales).
2. Si no hay IA o falla, se usa un diccionario de alimentos comunes,
   incluidos varios de uso habitual en Perú.
3. Si no se reconoce ninguna palabra, devuelve None y USDA se omite.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Optional

from app.search.base import json_de_respuesta

logger = logging.getLogger(__name__)

# Claves sin tildes y en minúsculas. Primero frases, luego palabras sueltas.
_FRASES = {
    "arroz blanco": "white rice",
    "arroz integral": "brown rice",
    "pechuga de pollo": "chicken breast",
    "muslo de pollo": "chicken thigh",
    "carne molida": "ground beef",
    "carne de res": "beef",
    "lomo de cerdo": "pork loin",
    "pan integral": "whole wheat bread",
    "pan blanco": "white bread",
    "leche descremada": "skim milk",
    "leche entera": "whole milk",
    "aceite de oliva": "olive oil",
    "mantequilla de mani": "peanut butter",
    "frejol negro": "black beans",
    "frijol negro": "black beans",
    "camote": "sweet potato",
    "papa amarilla": "potato",
    "clara de huevo": "egg white",
    "yema de huevo": "egg yolk",
    "queso fresco": "queso fresco",
    "jugo de naranja": "orange juice",
}

_PALABRAS = {
    # cereales y harinas
    "arroz": "rice", "avena": "oats", "quinua": "quinoa", "quinoa": "quinoa",
    "kiwicha": "amaranth", "trigo": "wheat", "maiz": "corn", "choclo": "corn",
    "pan": "bread", "fideos": "pasta", "pasta": "pasta", "tallarines": "spaghetti",
    "harina": "flour", "galleta": "cookie", "galletas": "cookies", "cebada": "barley",
    # tubérculos
    "papa": "potato", "papas": "potatoes", "yuca": "cassava", "olluco": "ulluco",
    # legumbres
    "frejol": "beans", "frejoles": "beans", "frijol": "beans", "frijoles": "beans",
    "lentejas": "lentils", "lenteja": "lentils", "garbanzos": "chickpeas",
    "garbanzo": "chickpeas", "arvejas": "peas", "habas": "fava beans",
    "pallares": "lima beans",
    # carnes, pescados y huevos
    "pollo": "chicken", "pechuga": "breast", "res": "beef", "carne": "meat",
    "cerdo": "pork", "pavo": "turkey", "cordero": "lamb", "higado": "liver",
    "pescado": "fish", "atun": "tuna", "salmon": "salmon", "bonito": "bonito",
    "jurel": "jack mackerel", "trucha": "trout", "camarones": "shrimp",
    "langostinos": "shrimp", "huevo": "egg", "huevos": "eggs", "jamon": "ham",
    "tocino": "bacon", "salchicha": "sausage",
    # lácteos
    "leche": "milk", "yogur": "yogurt", "yogurt": "yogurt", "queso": "cheese",
    "mantequilla": "butter", "crema": "cream",
    # frutas
    "palta": "avocado", "aguacate": "avocado", "platano": "banana",
    "banano": "banana", "manzana": "apple", "naranja": "orange",
    "mandarina": "tangerine", "limon": "lemon", "fresa": "strawberry",
    "fresas": "strawberries", "uva": "grapes", "uvas": "grapes", "pina": "pineapple",
    "papaya": "papaya", "mango": "mango", "sandia": "watermelon",
    "melon": "melon", "pera": "pear", "durazno": "peach", "maracuya": "passion fruit",
    "chirimoya": "cherimoya", "granadilla": "granadilla", "coco": "coconut",
    "arandanos": "blueberries", "kiwi": "kiwi",
    # verduras
    "tomate": "tomato", "cebolla": "onion", "ajo": "garlic", "zanahoria": "carrot",
    "lechuga": "lettuce", "espinaca": "spinach", "brocoli": "broccoli",
    "coliflor": "cauliflower", "pepino": "cucumber", "zapallo": "squash",
    "zapallito": "zucchini", "beterraga": "beets", "pimiento": "bell pepper",
    "aji": "chili pepper", "apio": "celery", "champinones": "mushrooms",
    "vainitas": "green beans", "repollo": "cabbage", "kion": "ginger",
    # otros
    "aceite": "oil", "azucar": "sugar", "miel": "honey", "mani": "peanuts",
    "almendras": "almonds", "nueces": "walnuts", "chocolate": "chocolate",
    "cafe": "coffee", "te": "tea", "jugo": "juice", "sal": "salt",
    # preparación
    "cocido": "cooked", "cocida": "cooked", "cocidos": "cooked", "cocidas": "cooked",
    "hervido": "boiled", "hervida": "boiled", "sancochado": "boiled",
    "sancochada": "boiled", "crudo": "raw", "cruda": "raw", "frito": "fried",
    "frita": "fried", "fritas": "fried", "asado": "roasted", "asada": "roasted",
    "horneado": "baked", "horneada": "baked", "plancha": "grilled", "integral": "whole grain", "blanco": "white",
    "blanca": "white", "negro": "black", "rojo": "red", "verde": "green",
    "descremado": "nonfat", "entero": "whole", "seco": "dry", "seca": "dry",
}

_VACIAS = {"de", "del", "con", "la", "el", "los", "las", "en", "y", "a", "al", "un", "una"}

_PROMPT = """Traduce al inglés el nombre de este alimento para buscarlo en la base \
USDA FoodData Central. Usa el término genérico que usaría USDA (por ejemplo \
"palta" -> "avocado, raw"; "arroz blanco cocido" -> "rice, white, cooked"). \
No añadas cantidades, marcas ni valores nutricionales.
Responde SOLO con JSON: {{"en": "<nombre en inglés>"}}

Alimento: {texto}"""


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto.lower())
    sin_tildes = "".join(c for c in base if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", sin_tildes).split())


def traducir_con_diccionario(texto: str) -> Optional[str]:
    """Traducción palabra a palabra de alimentos comunes. None si no reconoce nada."""
    norm = _normalizar(texto)
    if not norm:
        return None
    for frase in sorted(_FRASES, key=len, reverse=True):
        if frase in norm:
            norm = norm.replace(frase, f"§{_FRASES[frase].replace(' ', '_')}§")
    for frase in ("a la plancha",):
        norm = norm.replace(frase, "§grilled§")
    partes: list[str] = []
    reconocidas = 0
    for palabra in norm.split():
        if palabra.startswith("§"):
            partes.append(palabra.strip("§").replace("_", " "))
            reconocidas += 1
        elif palabra in _PALABRAS:
            partes.append(_PALABRAS[palabra])
            reconocidas += 1
        elif palabra not in _VACIAS:
            partes.append(palabra)  # marca o palabra desconocida: se conserva
    if not reconocidas:
        return None
    # Sin duplicados consecutivos ("chicken breast breast").
    limpio: list[str] = []
    for p in " ".join(partes).split():
        if not limpio or limpio[-1] != p:
            limpio.append(p)
    return " ".join(limpio)


def traducir_a_ingles(texto: str, proveedor: Any = None) -> Optional[str]:
    """Nombre en inglés para USDA, o None si no se pudo traducir."""
    texto = " ".join((texto or "").split())
    if not texto:
        return None
    if proveedor is not None:
        try:
            crudo = proveedor.generate(
                _PROMPT.format(texto=texto[:80]),
                format_json=True,
                options={"temperature": 0},
                timeout=30,
            )
            datos = json_de_respuesta(crudo, "en") or {}
            en = str(datos.get("en") or "").strip()
            # Debe parecer un nombre corto en inglés, no una frase con números.
            if en and len(en) <= 80 and re.fullmatch(r"[A-Za-z ,'()\-]+", en):
                return en
        except Exception as exc:  # cualquier fallo del modelo: diccionario
            logger.info("Traducción con IA no disponible (%s); se usa el diccionario.", exc)
    return traducir_con_diccionario(texto)
