"""Sugerencias de qué comer para cuadrar el día.

Todo el cálculo es determinista: compara lo consumido con los objetivos y
elige entre los alimentos y recetas guardados los que más aportan del
nutriente que falta. El modelo no interviene, así que las cifras que se
muestran salen siempre de la bóveda del usuario.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from app.core.errors import NutritionError
from app.core.nutrition import calcular_receta, calcular_totales_dia
from app.extensions.reglas import NOMBRES, MotorReglas, medidas_receta, nombres_receta
from app.models.domain import Alimento, Objetivos, Receta, RegistroDiario
from app.storage.vault import Vault

# Proporción del objetivo de kcal que tiene que faltar para avisar sin que
# el usuario lo pida.
UMBRAL_PROACTIVO = 0.25
# Ración máxima que se propone de un solo alimento.
_MAX_PORCION_G = 250

# g de grasa por 100 g a partir de los que es un ingrediente, no una comida.
_GRASA_DE_COCINA = 80

_MACROS = (
    # (clave en objetivos, campo del alimento, campo de Nutrientes, nombre, kcal/g)
    ("proteina_g", "proteina_g_por_100", "proteina_g", "proteína", 4.0),
    ("carbohidratos_g", "carbo_g_por_100", "carbo_g", "carbohidratos", 4.0),
    ("grasa_g", "grasa_g_por_100", "grasa_g", "grasa", 9.0),
)


@dataclass
class Opcion:
    id: str
    nombre: str
    cantidad: float
    unidad: str
    kcal: float
    macro: float
    es_receta: bool = False
    # Nutrientes con límite que no se pudieron comprobar.
    sin_dato: tuple[str, ...] = ()

    def frase(self, nombre_macro: str) -> str:
        cuanto = f"{self.cantidad:g} {self.unidad}"
        if self.es_receta:
            cuanto = "1 porción"
        return (
            f"**{cuanto} de {self.nombre}**: {self.kcal:.0f} kcal, "
            f"{self.macro:.0f} g de {nombre_macro}"
            + (f" (sin dato de {', '.join(self.sin_dato)})" if self.sin_dato else "")
        )

    def accion(self, fecha: str) -> dict[str, Any]:
        """Botón que la registra con estas cantidades exactas, sin pasar por la IA."""
        tipo = "agregar_receta" if self.es_receta else "agregar_item"
        cuanto = "1 porción" if self.es_receta else f"{self.cantidad:g} {self.unidad}"
        return {
            "capacidad": tipo,
            "etiqueta": f"Registrar {cuanto} de {self.nombre}",
            "operacion": {
                "tipo": tipo,
                "receta_id" if self.es_receta else "alimento_id": self.id,
                "cantidad": self.cantidad,
                "unidad": self.unidad,
                "fecha": fecha,
            },
        }


def _investigar(pregunta: str, consulta_en: str) -> dict[str, Any]:
    return {
        "capacidad": "investigar",
        "etiqueta": pregunta,
        "operacion": {"tipo": "investigar", "pregunta": pregunta, "consulta_en": consulta_en},
    }


def _buscar_receta(etiqueta: str, consulta: str) -> dict[str, Any]:
    return {
        "capacidad": "buscar_receta_web",
        "etiqueta": etiqueta,
        "operacion": {"tipo": "buscar_receta_web", "consulta": consulta},
    }


def _redondear(gramos: float) -> float:
    return float(max(30, min(_MAX_PORCION_G, round(gramos / 10) * 10)))


def _consumido(valor: Optional[float]) -> float:
    return 0.0 if valor is None else float(valor)


def calcular_faltantes(
    objetivos: Objetivos, total: Any
) -> dict[str, Optional[float]]:
    """Lo que falta de cada objetivo (negativo si se pasó). None si no hay meta."""
    return {
        "kcal": None
        if objetivos.kcal_diarias is None
        else objetivos.kcal_diarias - _consumido(total.kcal),
        **{
            clave: None
            if getattr(objetivos, clave) is None
            else getattr(objetivos, clave) - _consumido(getattr(total, campo))
            for clave, _, campo, _, _ in _MACROS
        },
    }


def _macro_prioritario(
    objetivos: Objetivos, faltan: dict[str, Optional[float]]
) -> Optional[tuple[str, str, str, str, float]]:
    mejor, mejor_ratio = None, 0.15  # menos del 15 % pendiente no merece aviso
    for macro in _MACROS:
        meta = getattr(objetivos, macro[0])
        pendiente = faltan.get(macro[0])
        if not meta or pendiente is None:
            continue
        ratio = pendiente / meta
        if ratio > mejor_ratio:
            mejor, mejor_ratio = macro, ratio
    return mejor


def _opciones_alimentos(
    alimentos: list[Alimento],
    macro: tuple[str, str, str, str, float],
    falta_macro: float,
    falta_kcal: Optional[float],
    motor: Optional[MotorReglas] = None,
    margen: Optional[dict[str, float]] = None,
) -> list[Opcion]:
    _, campo, _, _, factor = macro
    margen = margen or {}
    candidatos: list[tuple[float, Alimento]] = []
    for a in alimentos:
        valor, kcal = getattr(a, campo), a.kcal_por_100
        if not valor or not kcal or kcal <= 0:
            continue
        if (a.grasa_g_por_100 or 0) >= _GRASA_DE_COCINA:
            continue  # aceite o mantequilla: nadie los come solos
        if motor is not None and motor.evitar([a.nombre]):
            continue
        reparto = valor * factor / kcal  # parte de las kcal que aporta el macro
        if reparto >= 0.3:
            candidatos.append((reparto, a))

    def sin_dato(a: Alimento) -> tuple[str, ...]:
        return tuple(NOMBRES[c][0].lower() for c in margen if getattr(a, f"{c}_por_100") is None)

    # Primero los que se pueden comprobar contra los límites activos.
    candidatos.sort(key=lambda par: (bool(sin_dato(par[1])), -par[0]))
    opciones: list[Opcion] = []
    for _, a in candidatos:
        if len(opciones) == 3:
            break
        valor = getattr(a, campo)
        gramos = falta_macro / valor * 100
        if falta_kcal is not None and falta_kcal > 0:
            gramos = min(gramos, falta_kcal / a.kcal_por_100 * 100)
        gramos = _redondear(gramos)
        for c, libre in margen.items():
            if por_100 := getattr(a, f"{c}_por_100"):
                gramos = min(gramos, libre / por_100 * 100 // 10 * 10)
        if gramos < 30:
            continue  # lo que cabe en los límites no llega a una porción
        opciones.append(
            Opcion(
                id=a.id,
                nombre=a.nombre,
                cantidad=gramos,
                unidad=a.unidad_base.value,
                kcal=a.kcal_por_100 * gramos / 100,
                macro=valor * gramos / 100,
                sin_dato=sin_dato(a),
            )
        )
    return opciones


def _opcion_receta(
    recetas: list[Receta],
    vault: Vault,
    macro: tuple[str, str, str, str, float],
    falta_kcal: Optional[float],
    motor: Optional[MotorReglas] = None,
    margen: Optional[dict[str, float]] = None,
) -> Optional[Opcion]:
    _, _, campo, _, factor = macro
    mejor: Optional[tuple[float, Opcion]] = None
    for r in recetas:
        try:
            calc = calcular_receta(r, vault)
        except NutritionError:
            continue
        kcal, valor = calc.por_porcion.kcal, getattr(calc.por_porcion, campo)
        if not kcal or not valor:
            continue
        if falta_kcal is not None and kcal > falta_kcal * 1.1:
            continue
        sin_dato: tuple[str, ...] = ()
        if motor is not None:
            if motor.evitar(nombres_receta(r, {a.id: a for a in vault.read_alimentos()})):
                continue
            medidas = medidas_receta(calc)
            if any((medidas[c].minimo or 0) > libre for c, libre in (margen or {}).items()):
                continue
            sin_dato = tuple(NOMBRES[c][0].lower() for c in margen or {} if medidas[c].faltan)
        reparto = valor * factor / kcal
        if mejor is None or (not sin_dato, reparto) > (not mejor[1].sin_dato, mejor[0]):
            opcion = Opcion(r.id, r.nombre, 1, "porcion", kcal, valor, es_receta=True, sin_dato=sin_dato)
            mejor = (reparto, opcion)
    return mejor[1] if mejor else None


def sugerir(
    vault: Vault, registro: RegistroDiario, motor: Optional[MotorReglas] = None
) -> dict[str, Any]:
    """Qué comer para acercarse a los objetivos del día.

    Devuelve ``{"mensaje", "acciones", "faltan", "proactiva"}``:
    ``mensaje`` en Markdown, ``acciones`` botones para registrar cada opción
    (ver ``app.assistant.capacidades.Accion``) y ``proactiva`` si merece avisar
    sin que el usuario lo pida. Con ``motor``, los límites de las extensiones
    activas mandan sobre los objetivos y descartan lo que no cabe.
    """
    objetivos = vault.read_objetivos()
    if objetivos is None or objetivos.kcal_diarias is None:
        return {
            "mensaje": (
                "Para sugerirte qué comer necesito tus objetivos diarios. "
                "Configúralos en Configuración → Objetivos."
            ),
            "acciones": [
                {"capacidad": "objetivos", "etiqueta": "Fijar mis objetivos", "destino": "objetivos"}
            ],
            "faltan": None,
            "proactiva": False,
        }

    totales = calcular_totales_dia(registro, vault)
    total = totales.total
    margen, notas = {}, []
    if motor is not None:
        objetivos, notas = motor.ajustar_objetivos(objetivos)
        margen = motor.margen(totales)
    aviso = "".join(f"\n\n{n}" for n in notas)
    faltan = calcular_faltantes(objetivos, total)
    falta_kcal = faltan["kcal"] or 0.0
    meta_kcal = objetivos.kcal_diarias or 0.0
    proactiva = meta_kcal > 0 and falta_kcal / meta_kcal >= UMBRAL_PROACTIVO

    if falta_kcal <= 0.05 * meta_kcal:
        exceso = -falta_kcal
        mensaje = (
            f"Ya cubriste tu objetivo de **{meta_kcal:.0f} kcal** "
            + (f"(te pasaste {exceso:.0f} kcal). " if exceso > 20 else "de hoy. ")
            + (
                "Si aún tienes hambre, prioriza verduras y proteína magra."
                if motor is None
                else "Si aún tienes hambre, elige algo que respete los límites de tus extensiones."
            )
            + aviso
        )
        return {
            "mensaje": mensaje,
            "acciones": [_investigar(
                "¿Qué alimentos sacian con pocas calorías?", "satiety low energy density foods"
            )],
            "faltan": faltan,
            "proactiva": False,
        }

    macro = _macro_prioritario(objetivos, faltan)
    if macro is None:
        return {
            "mensaje": (
                f"Te faltan **{falta_kcal:.0f} kcal** para tu objetivo de hoy y "
                "tus macros van equilibrados. "
                + (
                    "Cualquier comida variada te sirve."
                    if motor is None
                    else "Elige algo variado que respete los límites de tus extensiones."
                )
                + aviso
            ),
            "acciones": [_buscar_receta("Buscar una receta equilibrada", "cena equilibrada")],
            "faltan": faltan,
            "proactiva": proactiva,
        }

    clave, _, _, nombre_macro, _ = macro
    falta_macro = float(faltan[clave] or 0.0)
    opciones = _opciones_alimentos(vault.read_alimentos(), macro, falta_macro, falta_kcal, motor, margen)
    receta = _opcion_receta(vault.read_recetas(), vault, macro, falta_kcal, motor, margen)
    if receta is not None:
        # Se muestran pocos botones: que la receta sea uno de ellos.
        opciones.insert(2, receta)

    lineas = [
        f"Te faltan **{falta_kcal:.0f} kcal** para tu objetivo de hoy, sobre todo "
        f"**{nombre_macro} ({falta_macro:.0f} g)**."
    ]
    if opciones:
        lineas.append("Con lo que tienes guardado:")
        lineas.extend(f"- {o.frase(nombre_macro)}" for o in opciones)
    elif motor is not None:
        lineas.append(
            "Nada de lo que tienes guardado aporta lo que falta sin pasarse de los límites "
            "de tus extensiones."
        )
    else:
        lineas.append(
            f"No tienes alimentos guardados ricos en {nombre_macro}; puedo buscar alguno."
        )
    acciones = [o.accion(registro.fecha.isoformat()) for o in opciones]
    # En genérico: ni la cifra ni el motivo del límite salen del equipo.
    poca_sal = " y baja en sodio" if "sodio_mg" in margen else ""
    acciones.append(
        _investigar("¿Qué alimentos tienen grasas saludables?", "healthy dietary fats food sources")
        if clave == "grasa_g"
        else _buscar_receta(f"Buscar una receta alta en {nombre_macro}{poca_sal}", f"alta en {nombre_macro}{poca_sal}")
    )
    return {
        "mensaje": "\n".join(lineas) + aviso,
        "acciones": acciones,
        "faltan": faltan,
        "proactiva": proactiva,
    }
