"""Intérprete de lenguaje natural → operación validada.

Habla con cualquier ProveedorIA (Ollama o API compatible con OpenAI).
No ejecuta operaciones: devuelve una Operacion validada y el bucle la ejecuta.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Optional

from app.prompts import cargar_prompt
from app.agent.operations import (
    Operacion,
    OperacionInvalida,
    ResponderOp,
    validar_operacion,
)
from app.core.nutrition import calcular_totales_dia
from app.core.results import TotalesDia
from app.core.texto import raices
from app.models.domain import (
    Alimento,
    Perfil,
    Receta,
    RegistroDiario,
)
from app.providers.base import ProveedorIA, es_local
from app.storage.vault import Vault


_SISTEMA_PROMPT = cargar_prompt("interprete")


_TIPOS_OPERACION = (
    "agregar_item, agregar_receta, eliminar_item, editar_item, "
    "consultar_totales, listar_items, consultar_alimentos, alta_alimento, "
    "registrar_actividad, responder, buscar_alimento, investigar, "
    "buscar_receta_web, sugerir, estimar_comida"
)


def _resumen_perfil(perfil: Optional[Perfil]) -> str:
    if perfil is None:
        return "Perfil no configurado."
    return (
        f"Edad: {perfil.edad}; Peso: {perfil.peso_kg} kg; "
        f"Altura: {perfil.altura_cm} cm; Sexo: {perfil.sexo.value}; "
        f"Objetivo: {perfil.objetivo.value}"
    )


def _relacionados_primero(elementos: list[Any], consulta: str) -> list[Any]:
    """Pone delante los que comparten palabras con la conversación.

    La lista del prompt está recortada: sin esto, los alimentos que quedan
    tras el límite no existen para el modelo.
    """
    buscadas = raices(consulta)
    if not buscadas:
        return list(elementos)

    def parecido(e: Any) -> float:
        propias = raices(e.nombre)
        return len(propias & buscadas) / len(propias) if propias else 0.0

    # sorted() es estable: los que empatan conservan el orden de la bóveda.
    return sorted(elementos, key=parecido, reverse=True)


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
    consulta: str = "",
    datos_personales: bool = True,
) -> str:
    """Construye el bloque de contexto que se pasa al modelo.

    ``consulta`` (mensaje y conversación) decide qué alimentos y recetas
    entran cuando no caben todos. Con ``datos_personales=False`` no se incluyen
    ni el perfil ni los totales: los cálculos se hacen en Python y el modelo no
    los necesita para elegir la operación.
    """
    hoy = hoy or date.today()
    alimentos = vault.read_alimentos()
    recetas = vault.read_recetas()

    lineas = [f"Fecha actual: {hoy.isoformat()}"]
    if datos_personales:
        lineas.append(f"Perfil: {_resumen_perfil(vault.read_perfil())}")
    lineas += [
        f"Alimentos disponibles: {_lista_alimentos(_relacionados_primero(alimentos, consulta))}",
        f"Recetas disponibles: {_lista_recetas(_relacionados_primero(recetas, consulta))}",
    ]
    if registro is not None:
        if datos_personales:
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
    conversacion = formatear_historial(historial)
    contexto = construir_contexto(
        vault,
        registro=registro,
        hoy=hoy,
        consulta=f"{mensaje}\n{conversacion}",
        datos_personales=es_local(client),
    )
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