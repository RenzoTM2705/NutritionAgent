"""Mediciones de salud en ``05-Salud/AAAA-MM.md`` de la bóveda, en una tabla legible."""

from __future__ import annotations

import re
import secrets
import shutil
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.texto import normalizar
from app.models.domain import RegistroDiario
from app.salud.seguridad import presion_en
from app.storage import frontmatter
from app.storage.fs import atomic_write_text, backup_file, read_text
from app.storage.vault import Vault, VaultError

Tipo = Literal["agua", "presion", "peso", "analisis", "cafeina", "alcohol", "ejercicio", "fuerza", "tabaco"]

# tipo -> (nombre, unidad, mínimo, máximo). Los rangos solo atrapan errores al teclear.
TIPOS: dict[str, tuple[str, str, float, float]] = {
    "agua": ("Agua", "ml", 10, 5000),
    "presion": ("Presión", "mmHg", 50, 300),
    "peso": ("Peso", "kg", 20, 400),
    "analisis": ("Análisis", "", 0, 100_000),
    "cafeina": ("Cafeína", "mg", 1, 2000),
    "alcohol": ("Alcohol", "bebidas", 0.5, 30),
    "ejercicio": ("Ejercicio", "min", 1, 1440),
    "fuerza": ("Fuerza", "min", 1, 600),
    "tabaco": ("Tabaco", "cigarrillos", 0, 100),
}
# Se guardan con la unidad que trae el informe: la app no convierte ni interpreta.
PRUEBAS: dict[str, tuple[str, tuple[str, ...]]] = {
    "creatinina": ("Creatinina", ("mg/dL", "µmol/L")),
    "tfg": ("Filtrado glomerular (TFGe)", ("mL/min/1,73 m²",)),
    "potasio": ("Potasio en sangre", ("mmol/L", "mEq/L")),
    "fosforo": ("Fósforo en sangre", ("mg/dL", "mmol/L")),
    "sodio": ("Sodio en sangre", ("mmol/L", "mEq/L")),
    "urea": ("Urea", ("mg/dL", "mmol/L")),
    "acido_urico": ("Ácido úrico", ("mg/dL", "µmol/L")),
    "bicarbonato": ("Bicarbonato", ("mmol/L", "mEq/L")),
    "hemoglobina": ("Hemoglobina", ("g/dL", "g/L")),
    "albumina_creatinina": ("Albúmina/creatinina en orina", ("mg/g", "mg/mmol")),
}
_FILA = re.compile(r"^\|(.*)\|\s*$")
_CORTE = re.compile(r"(?<!\\)\|")
_CABECERA = "| Fecha | Hora | Tipo | Valor | Unidad | Nota | id |"


class Medicion(BaseModel):
    model_config = {"extra": "forbid", "frozen": True}

    id: str = Field(default_factory=lambda: secrets.token_hex(4), pattern=r"^[0-9a-f]{8}$")
    fecha: date
    hora: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    tipo: Tipo
    valor: float = Field(allow_inf_nan=False)
    # Diastólica, solo en la presión.
    valor2: Optional[float] = Field(default=None, allow_inf_nan=False)
    prueba: Optional[str] = None
    unidad: str = ""
    nota: Optional[str] = Field(default=None, max_length=300)

    @field_validator("nota")
    @classmethod
    def _una_linea(cls, v: Optional[str]) -> Optional[str]:
        return " ".join(v.split()) or None if v else None

    @model_validator(mode="before")
    @classmethod
    def _unidad_por_defecto(cls, d: Any) -> Any:
        if isinstance(d, dict) and not d.get("unidad"):
            if d.get("tipo") == "analisis" and d.get("prueba") in PRUEBAS:
                return {**d, "unidad": PRUEBAS[d["prueba"]][1][0]}
            if d.get("tipo") in TIPOS:
                return {**d, "unidad": TIPOS[d["tipo"]][1]}
        return d

    @model_validator(mode="after")
    def _coherente(self) -> "Medicion":
        nombre, unidad, bajo, alto = TIPOS[self.tipo]
        if not bajo <= self.valor <= alto:
            raise ValueError(f"{nombre}: escribe un valor entre {bajo:g} y {alto:g}.")
        if (self.tipo == "presion") != (self.valor2 is not None):
            raise ValueError("La presión necesita los dos números, por ejemplo 120/80.")
        if self.valor2 is not None and not 30 <= self.valor2 < self.valor:
            raise ValueError("La presión baja (diastólica) debe ser menor que la alta (sistólica).")
        if (self.tipo == "analisis") != (self.prueba is not None):
            raise ValueError("Indica de qué prueba es el resultado.")
        if self.prueba is not None:
            if self.prueba not in PRUEBAS or self.unidad not in PRUEBAS[self.prueba][1]:
                raise ValueError("Esa prueba o su unidad no están en la lista.")
        elif self.unidad != unidad:
            raise ValueError(f"{nombre} se guarda en {unidad}.")
        return self

    @property
    def nombre(self) -> str:
        return PRUEBAS[self.prueba][0] if self.prueba else TIPOS[self.tipo][0]

    @property
    def cifra(self) -> str:
        n = f"{self.valor:g}" + (f"/{self.valor2:g}" if self.valor2 is not None else "")
        return f"{n.replace('.', ',')} {self.unidad}".strip()


class RegistroSalud:
    def __init__(self, vault: Vault) -> None:
        self._vault = vault

    @property
    def carpeta(self) -> Path:
        return self._vault.data_dir / "05-Salud"

    def _ruta(self, d: date) -> Path:
        return self.carpeta / f"{d.year:04d}-{d.month:02d}.md"

    def _leer(self, ruta: Path) -> list[Medicion]:
        if not ruta.exists():
            return []
        try:
            _, cuerpo = frontmatter.parse(read_text(ruta))
            salida = []
            for linea in cuerpo.splitlines():
                m = _FILA.match(linea)
                if not m or linea.strip() == _CABECERA or set(m.group(1)) <= set("|- :"):
                    continue
                fecha, hora, tipo, valor, unidad, nota, id_ = (
                    c.strip().replace("\\|", "|") for c in _CORTE.split(m.group(1))
                )
                tipo, _, prueba = tipo.partition(":")
                v1, _, v2 = valor.partition("/")
                salida.append(Medicion(
                    id=id_, fecha=date.fromisoformat(fecha), hora=hora or None, tipo=tipo,
                    valor=float(v1), valor2=float(v2) if v2 else None, prueba=prueba or None,
                    unidad=unidad, nota=nota or None,
                ))
            return salida
        except Exception as exc:
            # No se salta la fila: al reescribir el mes se perdería.
            raise VaultError(f"No se pudo leer {ruta.name} de 05-Salud: {exc}") from exc

    def _escribir(self, ruta: Path, lista: list[Medicion]) -> None:
        backup_file(ruta, self._vault.backup_root, self._vault._root_for_backup)
        if not lista:
            ruta.unlink(missing_ok=True)
            return
        filas = [
            "| " + " | ".join([
                m.fecha.isoformat(), m.hora or "",
                f"{m.tipo}:{m.prueba}" if m.prueba else m.tipo,
                f"{m.valor!r}" + (f"/{m.valor2!r}" if m.valor2 is not None else ""),
                m.unidad, (m.nota or "").replace("|", "\\|"), m.id,
            ]) + " |"
            for m in sorted(lista, key=lambda m: (m.fecha, m.hora or ""))
        ]
        cuerpo = "\n".join([f"# Salud {ruta.stem}", "", _CABECERA, "|" + " --- |" * 7, *filas]) + "\n"
        atomic_write_text(ruta, frontmatter.dump({"tipo": "salud", "mes": ruta.stem}, cuerpo))

    def agregar(self, m: Medicion) -> Medicion:
        ruta = self._ruta(m.fecha)
        with self._vault.bloqueo_escritura(ruta):
            self._escribir(ruta, [*self._leer(ruta), m])
        return m

    def borrar(self, id_: str, fecha: date) -> bool:
        ruta = self._ruta(fecha)
        with self._vault.bloqueo_escritura(ruta):
            lista = self._leer(ruta)
            quedan = [m for m in lista if m.id != id_]
            if len(quedan) == len(lista):
                return False
            self._escribir(ruta, quedan)
        return True

    def borrar_todo(self) -> None:
        """Mediciones, hojas y sus copias de seguridad. No se puede deshacer."""
        if self.carpeta.exists():
            shutil.rmtree(self.carpeta)
        raiz = self._vault.backup_root
        relativa = self.carpeta.resolve().relative_to(self._vault._root_for_backup.resolve())
        for dia in raiz.iterdir() if raiz.exists() else ():
            copia = dia / relativa
            if copia.is_dir():
                shutil.rmtree(copia)

    def listar(self, desde: date, hasta: date) -> list[Medicion]:
        """En orden, de la más antigua a la más reciente."""
        salida: list[Medicion] = []
        mes = desde.replace(day=1)
        while mes <= hasta:
            salida += self._leer(self._ruta(mes))
            mes = (mes + timedelta(days=32)).replace(day=1)
        return sorted(
            (m for m in salida if desde <= m.fecha <= hasta), key=lambda m: (m.fecha, m.hora or "")
        )

    # --- lo que miran las reglas ---
    def habitos(self, dia: date) -> dict[str, Optional[float]]:
        """Totales del día, de los últimos 7 y última presión. ``None``: sin registros."""
        semana = self.listar(dia - timedelta(days=6), dia)
        hoy = [m for m in semana if m.fecha == dia]

        def suma(lista: list[Medicion], tipo: str) -> Optional[float]:
            v = [m.valor for m in lista if m.tipo == tipo]
            return sum(v) if v else None

        minutos = suma(semana, "ejercicio")
        # El gimnasio que ya se anotó en la actividad cuenta, salvo que ese día
        # también esté aquí: sería contarlo dos veces.
        anotados = {m.fecha for m in semana if m.tipo in ("ejercicio", "fuerza")}
        for i in range(7):
            d = dia - timedelta(days=i)
            if d not in anotados and (gimnasio := _gimnasio(self._vault.read_registro(d))):
                minutos = (minutos or 0) + gimnasio
        fuerza = {m.fecha for m in semana if m.tipo == "fuerza"}
        presion = next((m for m in reversed(semana) if m.tipo == "presion"), None)
        return {
            "agua_ml": suma(hoy, "agua"),
            "cafeina_mg": suma(hoy, "cafeina"),
            "alcohol_bebidas": suma(hoy, "alcohol"),
            "ejercicio_min": minutos,
            "fuerza_sesiones": float(len(fuerza)) if fuerza else None,
            "presion_sistolica": presion.valor if presion else None,
            "presion_diastolica": presion.valor2 if presion else None,
        }


def _gimnasio(reg: Optional[RegistroDiario]) -> Optional[int]:
    return reg.actividad_dia.gimnasio_duracion_min if reg and reg.actividad_dia else None


# --- reconocer una medición escrita en el chat, sin IA -----------------------
_NUMEROS = {"un": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "medio": 0.5}
# Un vaso se cuenta como 250 ml; el botón enseña los ml antes de guardar.
_ML = {"ml": 1, "mililitro": 1, "l": 1000, "litro": 1000, "vaso": 250, "taza": 250}
_AGUA = re.compile(
    r"(?:hoy )?(?:tome|bebi|he tomado|he bebido|agrega|registra|anota) (\d+(?:\.\d+)?|"
    + "|".join(_NUMEROS) + r") (ml|mililitro|litro|l|vaso|taza)s? de agua(?: hoy)?"
)


def reconocer(texto: str, fecha: date) -> Optional[Medicion]:
    """«Tomé 2 vasos de agua» o «mi presión salió 130/85»."""
    if (p := presion_en(texto)) and re.search(r"presion|tension", normalizar(texto)):
        return Medicion(fecha=fecha, tipo="presion", valor=p[0], valor2=p[1])
    # «1.5» y «1,5»: normalizar quitaría el separador.
    limpio = " ".join(normalizar(re.sub(r"(\d)[.,](\d)", r"\1_\2", texto)).split()).replace("_", ".")
    if m := _AGUA.fullmatch(limpio):
        n = float(_NUMEROS.get(m.group(1), 0) or m.group(1))
        ml = n * _ML[m.group(2)]
        if TIPOS["agua"][2] <= ml <= TIPOS["agua"][3]:
            return Medicion(fecha=fecha, tipo="agua", valor=ml)
    return None
