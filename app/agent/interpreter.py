"""Intérprete de lenguaje natural → operación validada.

Habla con cualquier ProveedorIA (Ollama o API compatible con OpenAI).
No ejecuta operaciones: devuelve una Operacion validada y el bucle la ejecuta.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Optional

from app.agent.operations import (
    Operacion,
    OperacionInvalida,
    ResponderOp,
    validar_operacion,
)
from app.core.nutrition import calcular_totales_dia
from app.core.results import TotalesDia
from app.models.domain import (
    Alimento,
    Perfil,
    Receta,
    RegistroDiario,
)
from app.providers.base import ProveedorIA
from app.storage.vault import Vault


_SISTEMA_PROMPT = """Eres el intérprete de NutritionAgent. Tu única tarea es \
convertir el mensaje del usuario en UNA operación JSON válida.

Operaciones disponibles (responde SOLO con un objeto JSON que tenga una de \
estas formas; no añadas texto fuera del JSON):

1. Agregar un alimento existente:
   {"tipo": "agregar_item", "alimento_id": "<id>", "cantidad": <número>, \
"unidad": "g"|"ml"|"unidad"|"porcion", "etiqueta": <string|null>, \
"fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

2. Agregar una receta existente:
   {"tipo": "agregar_receta", "receta_id": "<id>", "cantidad": <número>, \
"unidad": "porcion", "etiqueta": <string|null>, \
"fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

3. Eliminar un item por su índice (1 = primero):
   {"tipo": "eliminar_item", "indice": <entero >= 1>, \
"fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

4. Editar un item existente por su índice (1 = primero). Al menos uno
   de cantidad, unidad o etiqueta debe indicarse:
   {"tipo": "editar_item", "indice": <entero >= 1>,
    "cantidad": <número|null>, "unidad": "g"|"ml"|"unidad"|"porcion"|null,
    "etiqueta": <string|null>, "fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

5. Consultar totales del día:
   {"tipo": "consultar_totales", "fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

6. Listar los items del día:
   {"tipo": "listar_items", "fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

7. Buscar alimentos en la bóveda por texto:
   {"tipo": "consultar_alimentos", "texto": "<subcadena>"}

8. Dar de alta un alimento nuevo (solo si el usuario lo pide explícitamente
   y proporciona al menos nombre y algún valor nutricional o deja claro
   que los desconoce):
   {"tipo": "alta_alimento", "nombre": "<nombre>",
    "unidad_base": "g"|"ml",
    "cantidad_referencia": <número|null>,
    "peso_referencia_g": <número|null>,
    "kcal_por_100": <número|null>, "proteina_g_por_100": <número|null>,
    "grasa_g_por_100": <número|null>, "carbo_g_por_100": <número|null>,
    "notas": <string|null>}

9. Registrar la actividad del día:
   {"tipo": "registrar_actividad",
    "horas_trabajo": <número|null>, "horas_de_pie": <número|null>,
    "pasos": <entero|null>, "gimnasio": <true|false|null>,
    "gimnasio_duracion_min": <entero|null>,
    "tipo_entrenamiento": <string|null>, "otros_deportes": <string|null>,
    "notas": <string|null>, "fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}

10. Responder sin ejecutar nada (aclaraciones, errores, saludos):
   {"tipo": "responder", "mensaje": "<texto>"}

11. Buscar los valores nutricionales de un alimento en internet (USDA,
    Open Food Facts y, si se pide, la web). La app muestra opciones y el
    usuario elige cuál guardar:
   {"tipo": "buscar_alimento", "consulta": "<nombre del alimento en español>",
    "consulta_en": "<el mismo nombre en inglés, término genérico>",
    "en_la_web": <true|false>,
    "cantidad": <número|null>, "unidad": "g"|"ml"|"unidad"|"porcion"|null}

12. Responder una pregunta de nutrición, alimentación, actividad física o \
salud con fuentes de internet (la app busca y cita las páginas):
   {"tipo": "investigar", "pregunta": "<la pregunta, clara y completa>",
    "tema": "nutricion"|"alimento"|"actividad"|"salud"|"receta"}

13. Buscar una receta en internet y proponerla (el usuario decide si la \
guarda):
   {"tipo": "buscar_receta_web", "consulta": "<plato o tipo de receta>"}

14. Sugerir qué comer para cuadrar los objetivos del día (la app calcula):
   {"tipo": "sugerir", "fecha": <"YYYY-MM-DD"|"hoy"|"ayer"|null>}


Reglas:
- TEMA: solo ayudas con alimentación, nutrición, recetas, actividad física, \
hábitos de salud relacionados y el uso de NutritionAgent. Si el mensaje trata \
de otra cosa (política, deportes como espectáculo, programación, finanzas, \
entretenimiento, tareas escolares…), usa "responder" para decir amablemente \
que solo puedes ayudar con su alimentación. Nunca uses "investigar" ni \
"buscar_receta_web" para temas ajenos.
- Usa "investigar" para preguntas generales ("¿la creatina es segura?", \
"¿cuánta proteína necesito?", "¿qué alimentos tienen más hierro?"). No \
respondas tú con datos de memoria: usa "investigar".
- Para los valores nutricionales de UN alimento concreto usa \
"buscar_alimento", no "investigar".
- Usa "buscar_receta_web" si el usuario pide una receta ("busca una receta \
de ceviche", "dame una receta alta en proteína"). Si pide registrar una \
receta que ya está en la lista, usa "agregar_receta".
- Usa "sugerir" si pregunta qué comer, qué le falta o cómo cuadrar sus \
macros hoy ("¿qué ceno?", "¿qué me falta para hoy?").
- Usa SOLO los ids de alimentos y recetas que aparecen en el contexto.
- Si hay CONVERSACIÓN RECIENTE, úsala para entender referencias como \
"agrégalo", "agrégalos", "eso", "lo mismo", "otra vez", "la mitad": se \
refieren a lo último que se habló (el alimento buscado o guardado y su \
cantidad). Las líneas "Sistema:" cuentan lo que el usuario hizo con botones \
(por ejemplo, guardar un alimento). Si aun así no está claro, pregunta con \
"responder".
- En "buscar_alimento", si el usuario menciona cuánto comió ("188 g de huevos \
revueltos"), pon esa cantidad en "cantidad" y "unidad", y en "consulta" solo \
el nombre del alimento.
- "consultar_alimentos" busca en la bóveda; "buscar_alimento", en internet.
  Si el usuario pide buscar un alimento que ya está en la lista, usa
  "consultar_alimentos". Si no está, o pide buscar o investigar en internet
  ("busca las calorías de la quinua", "investiga la Inca Kola"), usa
  "buscar_alimento".
- Si el usuario menciona un alimento que NO está en la lista, usa
  "buscar_alimento" con su nombre para que pueda elegir los datos y guardarlo.
  En "consulta" pon solo el nombre del alimento, sin cantidades.
- Si el usuario pide valores de un alimento, nunca los inventes ni los
  estimes: usa "buscar_alimento".
- En "buscar_alimento", "consulta_en" es solo la traducción del nombre al
  inglés ("palta" -> "avocado"; "arroz blanco cocido" -> "white rice cooked").
- "en_la_web": true solo si el usuario pide buscar en la web, en Google o en
  páginas de internet de forma expresa, o si ya no encontró el alimento en
  las bases de datos y pide buscar más. En cualquier otro caso, false.
- No inventes alimentos ni cantidades.
- Si la cantidad no está clara, usa "responder" para preguntar.
- El contexto incluye los items del día numerados desde 1; usa ese mismo \
orden para "eliminar_item" y "editar_item".
- Si el usuario menciona "ayer", usa fecha="ayer". Si no menciona fecha, \
usa fecha=null (el sistema usará hoy).
- No devuelvas nada más que el objeto JSON.
- Si el usuario pide añadir un alimento que no existe, propone "alta_alimento"
  con los datos que dé. No inventes valores: deja null los que no dé.
- En "alta_alimento" no pongas id: la app lo genera a partir del nombre.
- Si el usuario da los valores para otra cantidad ("una barra de 40 g tiene
  180 kcal"), copia los valores tal cual y pon "cantidad_referencia": 40; la
  app los convierte a 100 g. No hagas cálculos. Si no indica cantidad, deja
  "cantidad_referencia": null (se entiende por 100 g o 100 ml).
- Marca, alérgenos, precio u otros datos que mencione van en "notas".
- Para borrar la etiqueta de un item, usa "etiqueta": "".
- editar_item no cambia el alimento ni la receta; solo cantidad, unidad o etiqueta.
- Si el usuario describe su actividad del día ("hoy trabajé 8 h", "fui al
  gimnasio 1 h", "anduve 9000 pasos"), usa "registrar_actividad" con los
  datos que dé. No inventes valores: deja null los que no dé.
"""


_TIPOS_OPERACION = (
    "agregar_item, agregar_receta, eliminar_item, editar_item, "
    "consultar_totales, listar_items, consultar_alimentos, alta_alimento, "
    "registrar_actividad, responder, buscar_alimento, investigar, "
    "buscar_receta_web, sugerir"
)


def _resumen_perfil(perfil: Optional[Perfil]) -> str:
    if perfil is None:
        return "Perfil no configurado."
    return (
        f"Edad: {perfil.edad}; Peso: {perfil.peso_kg} kg; "
        f"Altura: {perfil.altura_cm} cm; Sexo: {perfil.sexo.value}; "
        f"Objetivo: {perfil.objetivo.value}"
    )


def _lista_alimentos(alimentos: list[Alimento], limite: int = 30) -> str:
    if not alimentos:
        return "(sin alimentos en la bóveda)"
    items = [f"{a.id}: {a.nombre}" for a in alimentos[:limite]]
    if len(alimentos) > limite:
        items.append(f"... y {len(alimentos) - limite} más")
    return "; ".join(items)


def _lista_recetas(recetas: list[Receta], limite: int = 20) -> str:
    if not recetas:
        return "(sin recetas en la bóveda)"
    items = [f"{r.id}: {r.nombre}" for r in recetas[:limite]]
    if len(recetas) > limite:
        items.append(f"... y {len(recetas) - limite} más")
    return "; ".join(items)


def _lista_items(
    registro: RegistroDiario,
    alimentos: list[Alimento],
    recetas: list[Receta],
    limite: int = 50,
) -> str:
    """Lista numerada de los items del día (mismo orden que eliminar/editar)."""
    if not registro.items:
        return "(sin items registrados)"
    nombres_alimento = {a.id: a.nombre for a in alimentos}
    nombres_receta = {r.id: r.nombre for r in recetas}
    lineas: list[str] = []
    for indice, item in enumerate(registro.items[:limite], start=1):
        if item.receta_id:
            nombre = f"receta {nombres_receta.get(item.receta_id, item.receta_id)}"
        else:
            ref = item.alimento_id or "?"
            nombre = nombres_alimento.get(ref, ref)
        etiqueta = f" [{item.etiqueta}]" if item.etiqueta else ""
        lineas.append(
            f"{indice}. {item.cantidad:g} {item.unidad.value} de "
            f"{nombre}{etiqueta}"
        )
    if len(registro.items) > limite:
        lineas.append(f"... y {len(registro.items) - limite} más")
    return "; ".join(lineas)


def _resumen_totales(t: TotalesDia) -> str:
    def v(x: Optional[float]) -> str:
        return "desconocido" if x is None else f"{x:.1f}"

    return (
        f"{v(t.total.kcal)} kcal, {v(t.total.proteina_g)} g prot, "
        f"{v(t.total.grasa_g)} g grasa, {v(t.total.carbo_g)} g carb "
        f"(fuente: {t.fuente.value})"
    )


def construir_contexto(
    vault: Vault,
    *,
    registro: Optional[RegistroDiario] = None,
    hoy: Optional[date] = None,
) -> str:
    """Construye el bloque de contexto que se pasa al modelo."""
    hoy = hoy or date.today()
    perfil = vault.read_perfil()
    alimentos = vault.read_alimentos()
    recetas = vault.read_recetas()

    lineas = [
        f"Fecha actual: {hoy.isoformat()}",
        f"Perfil: {_resumen_perfil(perfil)}",
        f"Alimentos disponibles: {_lista_alimentos(alimentos)}",
        f"Recetas disponibles: {_lista_recetas(recetas)}",
    ]
    if registro is not None:
        totales = calcular_totales_dia(registro, vault)
        lineas.append(f"Totales del día: {_resumen_totales(totales)}")
        lineas.append(
            f"Items registrados hoy ({len(registro.items)}, "
            f"numerados desde 1): {_lista_items(registro, alimentos, recetas)}"
        )
    else:
        lineas.append("Totales del día: (sin registro)")

    return "\n".join(lineas)


def _extraer_json(raw: str) -> str:
    """Quita bloques de código y texto alrededor del objeto JSON.

    Los modelos remotos suelen envolver la respuesta en ```json … ``` o
    añadir una frase antes/después aunque se les pida solo el JSON.
    """
    texto = (raw or "").strip()
    if texto.startswith("```"):
        lineas = texto.splitlines()[1:]
        while lineas and not lineas[-1].strip():
            lineas.pop()
        if lineas and lineas[-1].strip().startswith("```"):
            lineas.pop()
        texto = "\n".join(lineas).strip()
    inicio = texto.find("{")
    fin = texto.rfind("}")
    if inicio != -1 and fin > inicio:
        texto = texto[inicio : fin + 1]
    return texto


# Memoria de la conversación. Pocos turnos y recortados: un modelo local
# pequeño (4096 de contexto) se pierde si el prompt crece demasiado.
MAX_TURNOS_HISTORIAL = 6
MAX_CARACTERES_TURNO = 300
_ROLES = {"usuario": "Usuario", "asistente": "Asistente", "sistema": "Sistema"}


def formatear_historial(historial: Optional[list[Any]]) -> str:
    """Bloque «conversación reciente» para el prompt, o "" si no hay nada.

    Acepta [{"rol": "usuario"|"asistente"|"sistema", "texto": "..."}];
    ignora lo que no tenga esa forma (viene de la interfaz).
    """
    if not isinstance(historial, list):
        return ""
    lineas: list[str] = []
    for turno in historial[-MAX_TURNOS_HISTORIAL:]:
        if not isinstance(turno, dict):
            continue
        rol = _ROLES.get(str(turno.get("rol") or "").lower())
        texto = " ".join(str(turno.get("texto") or "").split())
        if not rol or not texto:
            continue
        if len(texto) > MAX_CARACTERES_TURNO:
            texto = texto[: MAX_CARACTERES_TURNO - 1].rstrip() + "…"
        lineas.append(f"{rol}: {texto}")
    if not lineas:
        return ""
    return (
        "--- CONVERSACIÓN RECIENTE (de la más antigua a la más reciente) ---\n"
        + "\n".join(lineas)
        + "\n--- FIN CONVERSACIÓN ---\n\n"
    )


def interpretar(
    mensaje: str,
    *,
    vault: Vault,
    client: ProveedorIA,
    registro: Optional[RegistroDiario] = None,
    hoy: Optional[date] = None,
    max_reintentos: int = 1,
    historial: Optional[list[Any]] = None,
) -> Operacion:
    """Convierte `mensaje` en una Operacion validada.

    - Envía el mensaje + contexto al modelo con format=json.
    - Limpia cercas de código y texto extra antes de parsear.
    - Valida contra el esquema. Reintenta una vez si falla.
    - Si tras los reintentos sigue fallando, devuelve ResponderOp con error.
    - Propaga los errores del proveedor si el servicio no responde.
    """
    contexto = construir_contexto(vault, registro=registro, hoy=hoy)
    conversacion = formatear_historial(historial)
    prompt_base = (
        f"{_SISTEMA_PROMPT}\n\n"
        f"--- CONTEXTO ---\n{contexto}\n--- FIN CONTEXTO ---\n\n"
        f"{conversacion}"
        f"Mensaje del usuario: {mensaje}"
    )
    # temperature, num_ctx y max_tokens los decide cada proveedor.
    ultimo_error: Optional[str] = None
    for intento in range(max_reintentos + 1):
        if intento == 0:
            prompt = prompt_base
        else:
            prompt = (
                f"{_SISTEMA_PROMPT}\n\n"
                f"--- CONTEXTO ---\n{contexto}\n--- FIN CONTEXTO ---\n\n"
                f"{conversacion}"
                f"Mensaje del usuario: {mensaje}\n\n"
                f"Tu respuesta anterior no fue válida: {ultimo_error}\n"
                f"Responde SOLO con un objeto JSON que tenga uno de los campos "
                f"'tipo' permitidos: {_TIPOS_OPERACION}. "
                f"No añadas texto fuera del JSON."
            )
        raw = client.generate(
            prompt,
            format_json=True,
        )

        try:
            data = json.loads(_extraer_json(raw))
        except json.JSONDecodeError as exc:
            ultimo_error = f"JSON no parseable: {exc}"
            continue

        try:
            return validar_operacion(data)
        except OperacionInvalida as exc:
            ultimo_error = str(exc)
            continue

    return ResponderOp(
        tipo="responder",
        mensaje=(
            "No he podido interpretar la petición como una operación válida. "
            f"Detalle: {ultimo_error}. Reformúlalo, por favor."
        ),
    )