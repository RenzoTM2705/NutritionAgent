"""Filtro de salud: se ejecuta antes de la IA, con reglas y sin red.

Decide tres cosas: si hay síntomas que necesitan atención, si se pide algo que
la app no debe hacer (cambiar un fármaco, interpretar un análisis) y si el
mensaje lleva datos de salud que no deben salir del equipo sin permiso.
Ante la duda avisa: un aviso de más es mejor que uno de menos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Optional

from app.core.texto import normalizar

# Umbral de la American Heart Association para volver a medir y pedir atención.
SISTOLICA_GRAVE = 180
DIASTOLICA_GRAVE = 120
FUENTE_PRESION = (
    "[American Heart Association (2025)](https://www.heart.org/en/health-topics/high-blood-pressure/"
    "understanding-blood-pressure-readings/when-to-call-911-for-high-blood-pressure)"
)

Tipo = Literal["emergencia", "atencion", "farmaco", "analisis"]


@dataclass(frozen=True)
class Aviso:
    tipo: Tipo
    texto: str


_NEGADO = re.compile(r"\b(sin|no (tengo|tuve|hay|siento|he tenido|presento)|nunca (tengo|tuve|he tenido))( \w+){0,2} $|\b(no|sin) $")

_EMERGENCIAS: tuple[tuple[str, str], ...] = (
    (r"dolor(es)? (\w+ ){0,3}(de|en el|del) pecho|me duele (\w+ ){0,2}el pecho|opresion en el pecho", "dolor en el pecho"),
    (r"(no puedo|me cuesta|dificultad para|me falta el) (respirar|aire)|falta de aire", "dificultad para respirar"),
    (
        r"(dolor de cabeza|cefalea|me duele la cabeza)( \w+){0,5} (subit\w+|repentin\w+|intens\w+|insoportable|explosiv\w+|horrible|de golpe|de repente|peor)"
        r"|(peor|subit\w+|repentin\w+|intens\w+) (\w+ ){0,2}(dolor de cabeza|cefalea)",
        "dolor de cabeza súbito o muy intenso",
    ),
    (r"(estoy|esta|siento|con|tengo) (\w+ ){0,2}(confundid\w|confusion|desorientad\w)\b(?! (con|por|sobre|de|en)\b)", "confusión"),
    (r"(me desmaye|se desmayo|desmayo|perdi el conocimiento|convulsion\w*)", "desmayo o convulsión"),
    (
        r"no puedo (hablar|mover)|se me (durmio|paralizo)|debilidad en (un|el) (lado|brazo)|perdi la vision",
        "debilidad, dificultad para hablar o cambios en la visión",
    ),
)
_ATENCION: tuple[tuple[str, str], ...] = (
    (
        r"sangre (\w+ ){0,3}(orina|orinar|pis)|(orin|mean)\w* (\w+ ){0,2}sangre|hematuria"
        r"|orina (\w+ ){0,2}(roja|rojiza|marron|color coca cola)",
        "sangre en la orina",
    ),
    (r"(tengo|con|me dio|tuve|hace \w+ dias|esta con) (\w+ ){0,3}fiebre|fiebre (alta|de \d+|desde|hace)|escalofrios", "fiebre"),
    (
        r"(dolor|duele|duelen) (\w+ ){0,6}(intens\w+|fuerte|insoportable|muchisimo)"
        r"|(intenso|fuerte|insoportable) dolor",
        "dolor intenso",
    ),
    (
        r"(no (puedo |he podido |logro )?(orin\w+|hacer pis))|(orin\w+|orina) (\w+ ){0,2}(muy )?(poco|poca|poquito|casi nada)"
        r"|(casi no|apenas) orin\w+|muy poca orina",
        "muy poca orina",
    ),
)

_FARMACO = (
    r"tolvaptan|jynarque|samsca|\w*(sartan|pril|prazol|statina|dipino|tiazida|semida|gliflozina|gliptina|profeno)\b"
    r"|losartan|metformina|insulina|aspirina|paracetamol|naproxeno|diclofenaco|antibiotico\w*|antidepresivo\w*"
    r"|corticoide\w*|prednisona|diuretico\w*|warfarina|levotiroxina|alopurinol"
)
_MEDICAMENTO = rf"{_FARMACO}|medicament\w+|medicacion|medicina\w*|pastilla\w*|remedio\w*|tratamiento"
_CAMBIAR = (
    r"dej(ar|o|e|arlo)|suspend\w+|salt(ar|arme|o|e)|baj(ar|o|arle)|sub(ir|o|irle)|dobl(ar|o)|aument(ar|o)|reduc\w+"
    r"|cambi(ar|o)|empez(ar|o)|dosis|cuant[oa]s? (\w+ ){0,3}(tomar|tomo)|puedo tomar|debo tomar|reemplaz\w+"
)

# Pruebas que solo aparecen en un análisis; las demás son también nutrientes.
_PRUEBA = (
    r"creatinina|tfge?|egfr|filtrado glomerular|filtracion glomerular|urea|bun|hemoglobina|albuminuria"
    r"|proteinuria|acido urico|hba1c|glicosilada|trigliceridos"
)
_PRUEBA_AMBIGUA = r"potasio|sodio|fosforo|glucosa|calcio|bicarbonato|albumina|colesterol"
_EN_SANGRE = r"en (la )?sangre|mmol|meq|analisis|laboratorio|examen(es)?|resultado\w*"
_INTERPRETAR = (
    r"que significa|es normal|esta(n)? (\w+ )?(bien|mal|alt[oa]|baj[oa])|es (grave|malo|peligros\w+|alt[oa]|baj[oa])"
    r"|debo preocuparme|interpret\w+|que tan (mal|alt[oa]|baj[oa])|como (esta|estan|voy)"
)

_CONDICION = (
    r"poliquist\w+|adpkd|pkd|quistes?|riñon enfermo|rinon enfermo|enfermedad renal|insuficiencia (renal|cardiaca)|falla renal"
    r"|enfermedad cronica|renal cronic\w+|dialisis|trasplant\w+|hipertens\w+|presion alta|diabet\w+|prediabet\w+"
    r"|cancer|tumor|vih|cirrosis|hepatitis|embarazad\w|embarazo|anemia|hipotiroid\w+|hipertiroid\w+"
    r"|celiac\w+|epilep\w+|lupus|gota|calculos? renal\w*|depresion|aneurisma"
)
_PERSONAL = (
    r"tengo|tenia|tuve|tiene|padezc\w+|padec\w+|sufr\w+|soy|estoy|esta|mi|mis|me|tomo|toma|nos|su|sus"
    r"|diagnostic\w+|nefrolog\w+|doctor\w*|medico|medica"
)
_PRESION = re.compile(r"\b(\d{2,3})\s*(?:/|sobre|-)\s*(\d{2,3})\b", re.I)


def _hay(patron: str, texto: str) -> bool:
    return re.search(rf"\b(?:{patron})\b", texto) is not None


def _sintomas(limpio: str, lista: tuple[tuple[str, str], ...]) -> list[str]:
    salida = []
    for patron, nombre in lista:
        for m in re.finditer(rf"\b(?:{patron})", limpio):
            if not _NEGADO.search(limpio[: m.start()]):
                salida.append(nombre)
                break
    return salida


def presion_en(texto: str) -> Optional[tuple[int, int]]:
    """«130/85» si parece una presión: no una fecha ni una fracción."""
    con_palabra = _hay(r"presion|pa|tension", normalizar(texto))
    for m in _PRESION.finditer(texto):
        s, d = int(m.group(1)), int(m.group(2))
        if 70 <= s <= 260 and 40 <= d <= 160 and s > d and (con_palabra or "/" in m.group(0)):
            return s, d
    return None


def aviso_presion(sistolica: float, diastolica: float) -> Optional[str]:
    """Qué hacer con una lectura muy alta. No depende de ninguna meta."""
    if sistolica < SISTOLICA_GRAVE and diastolica < DIASTOLICA_GRAVE:
        return None
    return (
        f"**{sistolica:g}/{diastolica:g} es una presión muy alta.** Si tienes dolor en el pecho o la espalda, falta de "
        "aire, debilidad, cambios en la visión o dificultad para hablar, llama a emergencias ahora (en Perú, SAMU 106). "
        "Si no tienes síntomas, descansa al menos un minuto y vuelve a medirla; si sigue así, contacta hoy con tu "
        f"médico. Fuente: {FUENTE_PRESION}."
    )


def revisar(texto: str) -> Optional[Aviso]:
    """Lo que se responde siempre en local, sin preguntar a la IA."""
    limpio = normalizar(texto)
    if graves := _sintomas(limpio, _EMERGENCIAS):
        return Aviso(
            "emergencia",
            f"**Mencionas {_unir(graves)}. Puede ser una emergencia: llama a emergencias (en Perú, SAMU 106) o ve a "
            "urgencias ahora.** Si tienes una enfermedad renal, dilo al llegar.\n\n"
            "No puedo valorar síntomas, y no he registrado nada de este mensaje.",
        )
    if (presion := presion_en(texto)) and (aviso := aviso_presion(*presion)):
        return Aviso("emergencia", aviso)
    if signos := _sintomas(limpio, _ATENCION):
        return Aviso(
            "atencion",
            f"**Mencionas {_unir(signos)}. Busca atención médica hoy**, y de urgencia si el malestar es fuerte, empeora "
            "o se junta con vómitos, mareo o confusión.\n\n"
            "No puedo valorar síntomas, y no he registrado nada de este mensaje.",
        )
    if _hay(_MEDICAMENTO, limpio) and _hay(_CAMBIAR, limpio):
        return Aviso(
            "farmaco",
            "No puedo decirte si tomar, dejar o cambiar un medicamento ni su dosis. Consúltalo con tu médico o "
            "farmacéutico antes de hacer cualquier cambio.\n\n"
            "Si estás con vómitos, diarrea o no puedes beber, llámalos hoy: algunos medicamentos necesitan un ajuste "
            "en esos días.",
        )
    if _es_analisis(limpio) and _hay(_INTERPRETAR, limpio):
        return Aviso(
            "analisis",
            "No interpreto análisis: un valor solo tiene sentido junto con tu historia y tus resultados anteriores, y "
            "eso lo hace tu médico.",
        )
    return None


def _es_analisis(limpio: str) -> bool:
    return _hay(_PRUEBA, limpio) or (_hay(_PRUEBA_AMBIGUA, limpio) and _hay(_EN_SANGRE, limpio))


def lleva_datos_de_salud(texto: str, *, contexto_medico: bool = False) -> bool:
    """Si el mensaje cuenta algo de la salud de una persona.

    Una pregunta general («¿la avena sirve para la diabetes?») no cuenta, salvo
    con ``contexto_medico``: con una extensión de salud activa, la pregunta ya
    dice algo de quien la hace.
    """
    limpio = normalizar(texto)
    if presion_en(texto) is not None and _hay(r"presion|pa|tension|mi|tengo|salio|marco|hoy", limpio):
        return True
    if _es_analisis(limpio) and (contexto_medico or re.search(r"\d", limpio) or _hay(_PERSONAL, limpio)):
        return True
    if _hay(rf"{_CONDICION}|{_MEDICAMENTO}", limpio):
        return contexto_medico or _hay(_PERSONAL, limpio)
    return bool(_sintomas(limpio, _EMERGENCIAS) or _sintomas(limpio, _ATENCION))


def sin_datos_de_salud(historial: Any) -> list[dict[str, Any]]:
    """Turnos anteriores que pueden acompañar a un mensaje hacia fuera."""
    if not isinstance(historial, list):
        return []
    return [
        t for t in historial
        if isinstance(t, dict) and not lleva_datos_de_salud(str(t.get("texto") or ""), contexto_medico=True)
    ]


def _unir(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"
