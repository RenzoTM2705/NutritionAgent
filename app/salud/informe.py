"""Resumen de un periodo y hoja para la consulta. Solo cuenta: no interpreta."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any, Optional

from app.core.errors import NutritionError
from app.core.nutrition import calcular_totales_dia
from app.extensions.paquete import Paquete
from app.models.nutrientes import NUTRIENTES_EXTRA
from app.salud.registro import PRUEBAS, Medicion, RegistroSalud
from app.storage.vault import Vault

_COMIDA = (("Proteína", "g", "proteina_g"),) + tuple(
    (n.etiqueta, n.unidad, n.campo) for n in NUTRIENTES_EXTRA
    if n.campo in ("sodio_mg", "potasio_mg", "fosforo_mg")
)


def _n(v: float, decimales: int = 0) -> str:
    return f"{v:.{decimales}f}".replace(".", ",")


def _dias(n: int) -> str:
    return f"{n} {'día' if n == 1 else 'días'}"


def _f(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def resumen_habitos(lista: list[Medicion]) -> list[str]:
    """Líneas sobre agua, presión, peso y hábitos. Los días sin anotar no son cero."""
    por: dict[str, list[Medicion]] = {}
    for m in lista:
        por.setdefault(m.tipo, []).append(m)
    lineas = []
    if p := por.get("presion"):
        lineas.append(
            f"Presión: media {_n(sum(m.valor for m in p) / len(p))}/{_n(sum(m.valor2 or 0 for m in p) / len(p))} mmHg "
            f"en {len(p)} {'medición' if len(p) == 1 else 'mediciones'}; la más alta, "
            f"{max(p, key=lambda m: (m.valor, m.valor2)).cifra}."
        )
    if p := por.get("peso"):
        cambio = p[-1].valor - p[0].valor
        lineas.append(
            f"Peso: {p[-1].cifra} el {_f(p[-1].fecha)}"
            + (f"; {'+' if cambio > 0 else '−' if cambio < 0 else ''}{_n(abs(cambio), 1)} kg desde el {_f(p[0].fecha)}." if len(p) > 1 else ".")
        )
    for tipo, nombre, unidad in (("agua", "Agua", "ml"), ("cafeina", "Cafeína", "mg"), ("alcohol", "Alcohol", "bebidas"), ("tabaco", "Tabaco", "cigarrillos")):
        if p := por.get(tipo):
            dias = len({m.fecha for m in p})
            total = sum(m.valor for m in p)
            lineas.append(f"{nombre}: media de {_n(total / dias, 1 if unidad == 'bebidas' else 0)} {unidad} en {_dias(dias)} con registro.")
    if p := por.get("ejercicio"):
        lineas.append(f"Ejercicio: {_n(sum(m.valor for m in p))} min en {_dias(len({m.fecha for m in p}))}.")
    if p := por.get("fuerza"):
        lineas.append(f"Fuerza: {_dias(len({m.fecha for m in p}))}.")
    return lineas


def resumen_comida(vault: Vault, desde: date, hasta: date) -> list[str]:
    """Medias solo con días de datos completos; los demás se cuentan aparte."""
    completos: dict[str, list[float]] = {c: [] for _, _, c in _COMIDA}
    parciales = dict.fromkeys(completos, 0)
    dias = 0
    with vault.cache_lecturas():
        for i in range((hasta - desde).days + 1):
            reg = vault.read_registro(desde + timedelta(days=i))
            if reg is None or not reg.items:
                continue
            try:
                t = calcular_totales_dia(reg, vault)
            except NutritionError:
                continue
            dias += 1
            for campo, valores in completos.items():
                if campo == "proteina_g":
                    valor, faltan = t.total.proteina_g, t.total.proteina_g is None
                else:
                    c = t.cobertura.get(campo)
                    valor, faltan = (c.minimo, c.faltan) if c else (None, True)
                if valor is None or faltan:
                    parciales[campo] += 1
                else:
                    valores.append(valor)
    if not dias:
        return []
    lineas = [f"Comidas registradas en {_dias(dias)}."]
    for nombre, unidad, campo in _COMIDA:
        v, p = completos[campo], parciales[campo]
        if v:
            lineas.append(
                f"{nombre}: media de {_n(sum(v) / len(v))} {unidad} en {_dias(len(v))} con datos completos"
                + (f"; en otros {p} faltan datos." if p else ".")
            )
        else:
            lineas.append(f"{nombre}: ningún día tiene los datos completos.")
    return lineas


def metas(paquetes: Iterable[tuple[Paquete, dict[str, Any]]]) -> list[str]:
    salida = []
    for p, respuestas in paquetes:
        for clave, valor in respuestas.items():
            q = p.preguntas[clave]
            legible = (
                ("Sí" if valor else "No") if isinstance(valor, bool)
                else f"{valor:g} {q.unidad or ''}".strip().replace(".", ",") if isinstance(valor, float)
                else _f(date.fromisoformat(valor)) if q.respuesta == "fecha" else valor
            )
            salida.append(f"{p.textos.mensajes[q.texto]} **{legible}**")
    return salida


def hoja_consulta(
    vault: Vault,
    salud: RegistroSalud,
    hasta: date,
    dias: int,
    *,
    paquetes: Iterable[tuple[Paquete, dict[str, Any]]] = (),
    preguntas: Optional[str] = None,
) -> str:
    desde = hasta - timedelta(days=dias - 1)
    lista = salud.listar(desde, hasta)
    perfil = vault.read_perfil()
    lineas = [
        "# Hoja para la consulta", "",
        (f"**{perfil.nombre}** · " if perfil and perfil.nombre else "") + f"Del {_f(desde)} al {_f(hasta)}", "",
        "Datos que anotó la propia persona en NutritionAgent. No es un informe médico.", "",
    ]

    def seccion(titulo: str, contenido: list[str]) -> None:
        if contenido:
            lineas.extend([f"## {titulo}", "", *(f"- {c}" for c in contenido), ""])

    seccion("Preguntas para la consulta", [q.strip() for q in (preguntas or "").splitlines() if q.strip()][:20])
    seccion("Metas y datos que tengo anotados", metas(paquetes))
    seccion("Resumen", resumen_habitos(lista))
    seccion("Alimentación", resumen_comida(vault, desde, hasta))
    # Los análisis se piden pocas veces al año: siempre se muestra el último.
    analisis = [m for m in salud.listar(hasta - timedelta(days=365), hasta) if m.tipo == "analisis"]
    seccion("Análisis del último año", [
        f"{PRUEBAS[p][0]}: " + "; ".join(f"{m.cifra} ({_f(m.fecha)})" for m in reversed(analisis) if m.prueba == p)
        for p in PRUEBAS if any(m.prueba == p for m in analisis)
    ])
    seccion("Mediciones de presión", [
        f"{_f(m.fecha)}{f' {m.hora}' if m.hora else ''}: {m.cifra}{f' ({m.nota})' if m.nota else ''}"
        for m in lista if m.tipo == "presion"
    ][-60:])
    return "\n".join(lineas).strip() + "\n"
