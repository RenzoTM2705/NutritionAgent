"""Motor de reglas: aplica los límites de las extensiones activas.

Python puro, sin IA ni red. Un dato que falta nunca cuenta como cumplido:
con un total incompleto solo se puede afirmar que un máximo ya se superó o que
un mínimo ya se alcanzó.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

from pydantic import BaseModel

from app.core.errors import NutritionError
from app.core.nutrition import calcular_receta
from app.core.results import RecetaCalculada, TotalesDia
from app.core.texto import normalizar, raices
from app.extensions.paquete import (
    Condicion,
    Limite,
    Paquete,
    PERIODO_HABITO,
    ReglaAlimento,
    ReglaInformar,
    ReglaLimite,
    ReglaTema,
)
from app.models.domain import Alimento, Objetivos, Perfil, Receta, RegistroDiario
from app.models.nutrientes import NUTRIENTES_EXTRA

Estado = Literal["cumple", "cerca", "supera", "por_debajo", "sin_datos", "en_curso", "informa"]

# Desde qué parte de un máximo se avisa de que queda poco.
CERCA = 0.8
# Una porción que se lleva más de esto del máximo del día merece aviso: es
# algo más de una de tres comidas. Criterio de la app, no clínico.
PARTE_DE_UNA_COMIDA = 0.4
# Aporte que no cambia nada aunque el máximo ya se haya superado.
INSIGNIFICANTE = 0.02

NOMBRES: dict[str, tuple[str, str]] = {
    "kcal": ("Calorías", "kcal"),
    "proteina_g": ("Proteína", "g"),
    "grasa_g": ("Grasa", "g"),
    "carbo_g": ("Carbohidratos", "g"),
    **{n.campo: (n.etiqueta, n.unidad) for n in NUTRIENTES_EXTRA},
}
# Aparte de NOMBRES, que recorre lo que aporta la comida.
NOMBRES_HABITO: dict[str, tuple[str, str]] = {
    "agua_ml": ("Agua", "ml"),
    "cafeina_mg": ("Cafeína", "mg"),
    "alcohol_bebidas": ("Alcohol", "bebidas"),
    "ejercicio_min": ("Ejercicio en 7 días", "min"),
    "fuerza_sesiones": ("Fuerza en 7 días", "sesiones"),
    "presion_sistolica": ("Presión alta (sistólica)", "mmHg"),
    "presion_diastolica": ("Presión baja (diastólica)", "mmHg"),
}
_BASE = ("kcal", "proteina_g", "grasa_g", "carbo_g")
_OBJETIVOS = {
    "kcal": "kcal_diarias", "proteina_g": "proteina_g",
    "grasa_g": "grasa_g", "carbo_g": "carbohidratos_g",
}


@dataclass(frozen=True)
class Medida:
    """Cuánto hay de un nutriente. Con ``faltan``, ``minimo`` es una cota inferior."""

    minimo: Optional[float]
    faltan: int = 0
    # Extremo alto de una estimación.
    alto: Optional[float] = None


class Evaluacion(BaseModel):
    extension: str
    regla: str
    tipo: str
    estado: Estado
    titulo: str
    detalle: str
    texto: str
    fuente: str
    url: str


@dataclass(frozen=True)
class _Limite:
    """Regla de límite con sus cifras ya resueltas para esta persona."""

    paquete: Paquete
    regla: ReglaLimite
    minimo: Optional[float]
    maximo: Optional[float]
    falta: Optional[str] = None  # dato sin el que no se puede calcular


@dataclass
class Pendiente:
    """Regla que no se aplica porque falta un dato."""

    extension: str
    regla: str
    falta: str


def cifra(valor: float, unidad: str) -> str:
    decimales = 1 if unidad in ("g", "bebidas") and valor < 10 and valor % 1 else 0
    if valor == 1:
        unidad = {"bebidas": "bebida", "sesiones": "sesión"}.get(unidad, unidad)
    return f"{valor:.{decimales}f} {unidad}".replace(".", ",")


@dataclass
class MotorReglas:
    paquetes: list[Paquete]
    perfil: Optional[Perfil] = None
    # Respuestas por extensión.
    respuestas: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.limites: list[_Limite] = []
        # Límites sobre lo que se anota en Salud, no sobre la comida.
        self.habitos: list[_Limite] = []
        self.informar: list[tuple[Paquete, ReglaInformar]] = []
        self.temas: list[tuple[Paquete, ReglaTema]] = []
        self.alimentos: list[tuple[Paquete, ReglaAlimento]] = []
        self.pendientes: list[Pendiente] = []
        for p in self.paquetes:
            for r in p.reglas:
                if r.tipo == "preguntar":
                    continue
                aplica, falta = self._aplica(p, r.cuando)
                if falta:
                    self.pendientes.append(Pendiente(p.id, r.id, falta))
                elif aplica and isinstance(r, ReglaAlimento):
                    self.alimentos.append((p, r))
                elif aplica and isinstance(r, ReglaInformar):
                    self.informar.append((p, r))
                elif aplica and isinstance(r, ReglaTema):
                    self.temas.append((p, r))
                elif aplica:
                    self._resolver(p, r)

    # --- condiciones y cifras ---
    def _dato(self, p: Paquete, dato: str) -> tuple[Any, str]:
        if dato.startswith("respuesta:"):
            clave = dato.partition(":")[2]
            return self.respuestas.get(p.id, {}).get(clave), "responder una pregunta"
        valor = getattr(self.perfil, dato, None)
        if dato == "sexo":
            valor = None if valor is None or valor.value == "no_especificado" else valor.value
        return valor, "completar tu perfil"

    def _aplica(self, p: Paquete, condiciones: list[Condicion]) -> tuple[bool, Optional[str]]:
        falta = None
        for c in condiciones:
            valor, que = self._dato(p, c.dato)
            if c.operador == "sin_respuesta":
                if valor is not None:
                    return False, None
            elif valor is None:
                falta = que
            elif not {
                "igual": lambda v=valor, c=c: v == c.valor,
                "distinto": lambda v=valor, c=c: v != c.valor,
                "desde": lambda v=valor, c=c: v >= c.valor,
                "hasta": lambda v=valor, c=c: v <= c.valor,
            }[c.operador]():
                return False, None  # una condición falsa basta para descartarla
        return True, falta

    def _cifra(self, p: Paquete, limite: Optional[Limite]) -> tuple[Optional[float], Optional[str]]:
        if limite is None:
            return None, None
        if limite.respuesta:
            indicada = self.respuestas.get(p.id, {}).get(limite.respuesta)
            if indicada is not None:
                return float(indicada), None
        if limite.valor is None:
            return None, "la cifra de tu médico, si te dio una"
        if not limite.por_kg:
            return limite.valor, None
        peso = self.respuestas.get(p.id, {}).get(limite.peso) if limite.peso else None
        if peso is None and self.perfil is None:
            return None, "completar tu perfil"
        return limite.valor * (peso or self.perfil.peso_kg), None

    def _resolver(self, p: Paquete, r: ReglaLimite) -> None:
        minimo, falta_min = self._cifra(p, r.minimo)
        maximo, falta_max = self._cifra(p, r.maximo)
        falta = falta_min or falta_max
        if falta:
            self.pendientes.append(Pendiente(p.id, r.id, falta))
        if minimo is not None and maximo is not None and minimo > maximo:
            # La cifra del médico contradice a la guía: se queda la del médico.
            if r.minimo.respuesta in self.respuestas.get(p.id, {}) and r.maximo.respuesta not in self.respuestas.get(p.id, {}):
                maximo = None
            else:
                minimo = None
        if minimo is not None or maximo is not None:
            lista = self.habitos if r.metrica in PERIODO_HABITO else self.limites
            lista.append(_Limite(p, r, minimo, maximo))

    # --- evaluación ---
    def _salida(
        self, p: Paquete, r: Any, estado: Estado, titulo: str, detalle: str
    ) -> Evaluacion:
        fuente = p.fuentes[r.fuente]
        return Evaluacion(
            extension=p.manifiesto.nombre, regla=f"{p.id}/{r.id}", tipo=r.tipo, estado=estado,
            titulo=titulo, detalle=detalle, texto=p.textos.mensajes[r.texto],
            fuente=f"{fuente.titulo} ({fuente.anio})", url=fuente.url,
        )

    @staticmethod
    def _comparar(l: _Limite, m: Medida) -> tuple[Estado, str]:
        _, unidad = NOMBRES[l.regla.metrica]
        if m.minimo is None:
            return "sin_datos", "sin datos suficientes"
        hay = cifra(m.minimo, unidad)
        if m.faltan:
            hay = f"al menos {hay}"
        if l.maximo is not None:
            de = f"{hay} de un máximo de {cifra(l.maximo, unidad)}"
            if m.minimo > l.maximo:
                return "supera", de
            if m.faltan:
                return "sin_datos", f"{de}; faltan datos"
            if m.minimo > CERCA * l.maximo or (m.alto or 0) > l.maximo:
                return "cerca", de
        if l.minimo is not None:
            if m.minimo < l.minimo:
                de = f"{hay} de un mínimo de {cifra(l.minimo, unidad)}"
                if m.faltan:
                    return "sin_datos", f"{de}; faltan datos"
                return ("cerca" if m.minimo >= CERCA * l.minimo else "por_debajo"), de
            if l.maximo is None:
                return "cumple", f"{hay}; mínimo {cifra(l.minimo, unidad)}"
            de = f"{hay}, entre {cifra(l.minimo, unidad)} y {cifra(l.maximo, unidad)}"
        return "cumple", de

    def _por_nombre(self, nombres: Iterable[str]) -> list[Evaluacion]:
        nombres = list(dict.fromkeys(nombres))
        salida = []
        for p, r in self.alimentos:
            if hallados := [n for n in nombres if _coincide(r, n)]:
                salida.append(self._salida(
                    p, r, "supera" if r.tipo == "evitar" else "cerca",
                    "Evitar" if r.tipo == "evitar" else "Aviso", ", ".join(hallados[:5]),
                ))
        return salida

    def evaluar_dia(
        self, totales: TotalesDia, nombres: Iterable[str], *, en_curso: bool = False
    ) -> list[Evaluacion]:
        """Con ``en_curso`` (hoy), un mínimo sin alcanzar todavía no es un fallo."""
        medidas = _del_dia(totales)
        salida = []
        for l in self.limites:
            if l.regla.por == "dia":
                estado, detalle = self._comparar(l, medidas[l.regla.metrica])
                if en_curso and estado == "por_debajo":
                    estado = "en_curso"
                salida.append(self._salida(l.paquete, l.regla, estado, NOMBRES[l.regla.metrica][0], detalle))
        return salida + self._por_nombre(nombres)

    def evaluar_porcion(
        self,
        medidas: Mapping[str, Medida],
        nombres: Iterable[str],
        dia: Optional[TotalesDia] = None,
    ) -> list[Evaluacion]:
        """Una porción de receta o un plato estimado.

        Con ``dia`` cuenta también lo ya registrado: un plato moderado puede
        pasar el máximo si queda poco margen.
        """
        antes = _del_dia(dia) if dia is not None and dia.items else {}
        salida = []
        for l in self.limites:
            m = medidas.get(l.regla.metrica, Medida(None, 1))
            titulo, unidad = NOMBRES[l.regla.metrica]
            if l.regla.por == "porcion":
                estado, detalle = self._comparar(l, m)
            elif l.maximo is None:
                continue  # un mínimo diario no se le exige a un solo plato
            elif m.minimo is None:
                estado, detalle = "sin_datos", "sin datos suficientes"
            else:
                parte = m.minimo / l.maximo if l.maximo else float(m.minimo > 0) * 2
                detalle = (
                    f"{'al menos ' if m.faltan else ''}{cifra(m.minimo, unidad)}, "
                    f"el {parte:.0%} de tu máximo del día".replace("%", " %")
                )
                previo = antes.get(l.regla.metrica, Medida(0.0))
                suma = m.minimo + (previo.minimo or 0.0)
                if parte > 1:
                    estado = "supera"
                elif previo.minimo and suma > l.maximo:
                    estado = "supera"
                    detalle = (
                        f"{cifra(m.minimo, unidad)}; con lo ya registrado, "
                        f"{'al menos ' if m.faltan or previo.faltan else ''}{cifra(suma, unidad)} "
                        f"de un máximo de {cifra(l.maximo, unidad)}"
                    )
                elif parte > PARTE_DE_UNA_COMIDA:
                    estado = "cerca"
                elif suma > CERCA * l.maximo:
                    estado = "cerca"
                    detalle += f"; con lo ya registrado, el {suma / l.maximo:.0%}".replace("%", " %")
                elif previo.faltan:
                    estado = "sin_datos"
                    detalle += "; faltan datos de lo ya registrado"
                else:
                    estado = "sin_datos" if m.faltan else "cumple"
            salida.append(self._salida(l.paquete, l.regla, estado, titulo, detalle))
        return salida + self._por_nombre(nombres)

    def evaluar_habitos(self, valores: Mapping[str, Optional[float]]) -> list[Evaluacion]:
        """Lo anotado en Salud. Un mínimo sin alcanzar es solo un «vas por»."""
        salida = []
        con_maximo = {l.regla.metrica for l in self.habitos if l.maximo is not None}
        for l in self.habitos:
            campo = l.regla.metrica
            titulo, unidad = NOMBRES_HABITO[campo]
            hay = valores.get(campo)
            if l.maximo is not None:
                tope = f"máximo {cifra(l.maximo, unidad)}"
                if hay is None:
                    estado, detalle = "sin_datos", f"sin registros; {tope}"
                else:
                    estado = "supera" if hay > l.maximo else (
                        # En la presión no hay «queda poco»: o pasa de la meta o no.
                        "cerca" if hay > CERCA * l.maximo and l.regla.por != "lectura" else "cumple"
                    )
                    detalle = f"{cifra(hay, unidad)}; {tope}"
            elif campo in con_maximo:
                continue  # con un máximo indicado no se empuja a llegar a un mínimo
            else:
                meta = f"meta {cifra(l.minimo, unidad)}"
                estado = "sin_datos" if hay is None else "cumple" if hay >= l.minimo else "en_curso"
                detalle = f"{'sin registros' if hay is None else cifra(hay, unidad)}; {meta}"
            salida.append(self._salida(l.paquete, l.regla, estado, titulo, detalle))
        vigilados = {l.regla.metrica for l in self.habitos}
        for p, r in self.informar:
            if r.metrica in vigilados:
                continue
            titulo, unidad = NOMBRES_HABITO[r.metrica]
            hay = valores.get(r.metrica)
            detalle = "sin registros" if hay is None else cifra(hay, unidad)
            if r.referencia and (ref := self.respuestas.get(p.id, {}).get(r.referencia)) is not None:
                detalle += f"; tu médico indicó {cifra(ref, unidad)}"
            salida.append(self._salida(p, r, "informa", titulo, detalle))
        return salida

    def temas_de(self, texto: str) -> list[Evaluacion]:
        """Avisos sobre lo que el usuario acaba de mencionar."""
        presentes = raices(texto)
        return [
            self._salida(p, r, "informa", "Aviso", ", ".join(halladas))
            for p, r in self.temas
            if (halladas := [w for w in r.palabras if (b := raices(w)) and b <= presentes])
        ]

    # --- sugerencias ---
    def evitar(self, nombres: Iterable[str]) -> bool:
        nombres = list(nombres)
        return any(r.tipo == "evitar" and any(_coincide(r, n) for n in nombres) for _, r in self.alimentos)

    def margen(self, totales: TotalesDia) -> dict[str, float]:
        """Cuánto cabe aún de cada nutriente, con el máximo más estricto."""
        medidas = _del_dia(totales)
        libre: dict[str, float] = {}
        for l in self.limites:
            if l.maximo is None:
                continue
            campo = l.regla.metrica
            usado = (medidas[campo].minimo or 0.0) if l.regla.por == "dia" else 0.0
            queda = max(l.maximo - usado, INSIGNIFICANTE * l.maximo)
            libre[campo] = min(libre.get(campo, queda), queda)
        return libre

    def ajustar_objetivos(self, objetivos: Objetivos) -> tuple[Objetivos, list[str]]:
        """Si un objetivo choca con una regla, manda la regla y se explica."""
        cambios: dict[str, float] = {}
        notas: list[str] = []
        # Los máximos al final: si dos extensiones se contradicen, mandan ellos.
        for limite in ("minimo", "maximo"):
            for l in self.limites:
                campo, tope = _OBJETIVOS.get(l.regla.metrica), getattr(l, limite)
                if campo is None or tope is None or l.regla.por != "dia":
                    continue
                meta = cambios.get(campo, getattr(objetivos, campo))
                if meta is None or (meta <= tope if limite == "maximo" else meta >= tope):
                    continue
                cambios[campo] = tope
                nombre, unidad = NOMBRES[l.regla.metrica]
                notas.append(
                    f"Tu objetivo de {nombre.lower()} es {cifra(getattr(objetivos, campo), unidad)}, "
                    f"pero «{l.paquete.manifiesto.nombre}» marca un {'mínimo' if limite == 'minimo' else 'máximo'} "
                    f"de {cifra(tope, unidad)}: uso ese límite."
                )
        return objetivos.model_copy(update=cambios), notas


# --- medidas ----------------------------------------------------------------
def _del_dia(t: TotalesDia) -> dict[str, Medida]:
    if not t.items:
        return {c: Medida(None) for c in NOMBRES}
    salida = {}
    for campo in _BASE:
        conocidos = [v for it in t.items if (v := getattr(it.nutrientes, campo)) is not None]
        salida[campo] = Medida(sum(conocidos) if conocidos else None, len(t.items) - len(conocidos))
    for n in NUTRIENTES_EXTRA:
        c = t.cobertura.get(n.campo)
        salida[n.campo] = Medida(c.minimo, c.faltan) if c else Medida(None, len(t.items))
    return salida


def medidas_receta(calc: RecetaCalculada) -> dict[str, Medida]:
    salida = {}
    for campo in _BASE:
        v = getattr(calc.por_porcion, campo)
        salida[campo] = Medida(v, 0 if v is not None else 1)
    for n in NUTRIENTES_EXTRA:
        c = calc.cobertura.get(n.campo)
        if c is None or c.minimo is None:
            salida[n.campo] = Medida(None, 1)
        else:
            salida[n.campo] = Medida(c.minimo / calc.rendimiento_porciones, c.faltan)
    return salida


def medidas_estimacion(e: Any) -> dict[str, Medida]:
    salida = {}
    for campo in NOMBRES:
        total = e.total.get(campo)
        if total is not None:
            salida[campo] = Medida(total, 0, (e.rango.get(campo) or (total, total))[1])
        else:
            salida[campo] = Medida(e.al_menos.get(campo), 1)
    return salida


def nombres_receta(receta: Receta, alimentos: Mapping[str, Alimento]) -> list[str]:
    return [
        *(alimentos[i.alimento_id].nombre for i in receta.ingredientes if i.alimento_id in alimentos),
        *receta.sin_contar,
        *receta.al_gusto,
    ]


def nombres_registro(
    registro: RegistroDiario, alimentos: Mapping[str, Alimento], recetas: Mapping[str, Receta]
) -> list[str]:
    salida: list[str] = []
    for it in registro.items:
        if it.alimento_id in alimentos:
            salida.append(alimentos[it.alimento_id].nombre)
        elif it.receta_id in recetas:
            salida.extend(nombres_receta(recetas[it.receta_id], alimentos))
    return salida


def evaluar_receta(motor: MotorReglas, receta: Receta, vault: Any) -> list[Evaluacion]:
    alimentos = {a.id: a for a in vault.read_alimentos()}
    try:
        medidas = medidas_receta(calcular_receta(receta, vault))
    except NutritionError:
        medidas = {}
    return motor.evaluar_porcion(medidas, nombres_receta(receta, alimentos))


def _coincide(r: ReglaAlimento, nombre: str) -> bool:
    limpio = normalizar(nombre)
    if any(normalizar(s) in limpio for s in r.salvo):
        return False
    presentes = raices(nombre)
    return any((buscadas := raices(a)) and buscadas <= presentes for a in r.alimentos)
