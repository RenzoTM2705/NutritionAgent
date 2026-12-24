"""Capa de almacenamiento sobre la bóveda Markdown.

Alcance actual: perfil, objetivos, actividad habitual, alimentos,
recetas y registro diario.

Reglas:
- Vault es la única puerta de entrada/salida a la bóveda.
- Cada write_* hace backup del archivo existente antes de sobrescribir.
- Los errores de parseo se propagan como VaultError con contexto.
- Los formatos con listas anidadas usan secciones Markdown con
  bloques ```yaml``` internos, parseados con el parser de frontmatter
  reutilizado sobre el contenido de cada bloque.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Iterator

from app.models.domain import (
    ActividadDia,
    ActividadHabitual,
    Alimento,
    IngredienteReceta,
    ItemComida,
    Objetivos,
    Perfil,
    Receta,
    RegistroDiario,
    validar_unidad_base,
)
from app.models.nutrientes import CAMPOS_EXTRA_POR_100, NUTRIENTES_EXTRA
from app.storage import frontmatter
from app.storage.fs import (
    atomic_write_text,
    backup_file,
    read_text,
)

from app.core.cobertura import describir
from app.core.report_models import (
    ReporteDiario,
    ReporteMensual,
    ReporteSemanal,
)

# ---------------------------------------------------------------------------
# Meses sin acentos, para rutas portables
# ---------------------------------------------------------------------------
_MESES = [
    "01-Enero", "02-Febrero", "03-Marzo", "04-Abril",
    "05-Mayo", "06-Junio", "07-Julio", "08-Agosto",
    "09-Septiembre", "10-Octubre", "11-Noviembre", "12-Diciembre",
]


def _month_dir(d: date) -> str:
    return _MESES[d.month - 1]


# ---------------------------------------------------------------------------
# Errores
# ---------------------------------------------------------------------------
class VaultError(Exception):
    """Error de la capa Vault."""


class DuplicateIdError(VaultError):
    """El id ya existe."""


# ---------------------------------------------------------------------------
# Utilidades para listas planas: '## <id>' + bloque ```yaml```
# ---------------------------------------------------------------------------
def _meta_plana(meta: dict[str, Any]) -> dict[str, Any]:
    """Convierte valores anidados (extras) a JSON de una línea.

    El frontmatter solo guarda escalares. Los campos libres se escriben
    como JSON para que sigan siendo legibles por máquina y no rompan el
    parser de una línea por clave.
    """
    out: dict[str, Any] = {}
    for clave, valor in meta.items():
        if isinstance(valor, (dict, list)):
            out[clave] = json.dumps(valor, ensure_ascii=False, sort_keys=True)
        else:
            out[clave] = valor
    return out


def _dump_items(items: Iterable[dict[str, Any]]) -> str:
    """Serializa una lista de dicts como secciones '## id' + bloque ```yaml."""
    out: list[str] = []
    for item in items:
        item_id = item["id"]
        meta = {
            k: v for k, v in _meta_plana(item).items() if k != "id"
        }
        block = frontmatter.dump(meta, "")
        lines = block.splitlines()
        inner = lines[1:-1] if lines and lines[0] == "---" else lines
        out.append(f"## {item_id}")
        out.append("")
        out.append("```yaml")
        out.extend(inner)
        out.append("```")
        out.append("")
    return "\n".join(out)


_DATOS_REPORTE_ENCABEZADO = "## Datos de la aplicación"
_DATOS_REPORTE_FENCE = "```json"

# Campos opcionales de las recetas; las versiones hasta la 0.3.0 no los leen.
_CAMPOS_ESTIMACION = ("origen", "confianza", "url", "pasos", "sin_contar", "al_gusto")
_CAMPOS_LISTA = ("pasos", "sin_contar", "al_gusto")  # JSON en una línea
_CAMPOS_RANGO = ("cantidad_min", "cantidad_max")


def _lineas_datos_reporte(modelo: Any) -> list[str]:
    """Bloque JSON que permite reconstruir el reporte sin parsear tablas."""
    payload = modelo.model_dump(mode="json")
    return [
        "",
        _DATOS_REPORTE_ENCABEZADO,
        "",
        _DATOS_REPORTE_FENCE,
        json.dumps(payload, ensure_ascii=False, indent=2),
        "```",
    ]


def _lineas_extras(cobertura: dict[str, Any], **palabras: str) -> list[str]:
    """Filas de nutrientes adicionales; ninguna si no se conoce nada."""
    return [
        f"| {n.etiqueta} | {describir(cobertura[n.campo], n.unidad, **palabras)} |"
        for n in NUTRIENTES_EXTRA
        if n.campo in cobertura
    ]


def _leer_datos_reporte(text: str) -> dict[str, Any]:
    """Extrae y valida el bloque JSON de un reporte generado por la app."""
    idx = text.rfind(_DATOS_REPORTE_ENCABEZADO)
    if idx == -1:
        raise VaultError(
            "El reporte no contiene el bloque de datos de la aplicación. "
            "Regenéralo con los comandos /reporte."
        )
    resto = text[idx:]
    inicio = resto.find(_DATOS_REPORTE_FENCE)
    if inicio == -1:
        raise VaultError("El bloque de datos del reporte no tiene apertura ```json.")
    inicio += len(_DATOS_REPORTE_FENCE)
    fin = resto.find("```", inicio)
    if fin == -1:
        raise VaultError("El bloque de datos del reporte no tiene cierre.")
    raw = resto[inicio:fin].strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise VaultError(f"Los datos del reporte no son JSON válido: {exc}") from exc
    if not isinstance(data, dict):
        raise VaultError("Los datos del reporte no son un objeto JSON.")
    return data


def _parse_items(body: str, *, id_key: str = "id") -> list[dict[str, Any]]:
    """Parsea secciones '## id' + ```yaml ... ``` y devuelve dicts con id."""
    items: list[dict[str, Any]] = []
    lines = body.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.startswith("## "):
            item_id = line[3:].strip()
            if not item_id:
                raise VaultError("Sección '## ' sin id.")
            i += 1
            while i < n and lines[i].strip() == "":
                i += 1
            if i >= n or lines[i].strip() != "```yaml":
                raise VaultError(f"Sección '## {item_id}' sin bloque ```yaml.")
            i += 1
            block_lines: list[str] = []
            while i < n and lines[i].strip() != "```":
                block_lines.append(lines[i])
                i += 1
            if i >= n:
                raise VaultError(f"Bloque ```yaml sin cierre en '## {item_id}'.")
            i += 1
            block_text = "---\n" + "\n".join(block_lines) + "\n---\n"
            meta, _ = frontmatter.parse(block_text)
            meta[id_key] = item_id
            items.append(meta)
        else:
            i += 1
    return items


# ---------------------------------------------------------------------------
# Vault
# ---------------------------------------------------------------------------
class Vault:
    # Claves de frontmatter que no forman parte del modelo y se ignoran al leer.
    _META_IGNORADAS = {"tipo", "version"}

    def __init__(
        self,
        data_dir: Path,
        backup_root: Path,
        *,
        root_for_backup: Path | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.backup_root = Path(backup_root)
        self._root_for_backup = Path(root_for_backup) if root_for_backup else self.data_dir
        # Caché de lecturas con alcance de operación (ver cache_lecturas).
        self._cache_depth = 0
        self._cache_alimentos: list[Alimento] | None = None
        self._cache_recetas: list[Receta] | None = None
        # Un lock reentrante por archivo para escrituras concurrentes.
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    # --- concurrencia y caché ---
    @contextmanager
    def bloqueo_escritura(self, path: Path) -> Iterator[None]:
        """Serializa las escrituras sobre un mismo archivo."""
        # normcase + abspath evita que Windows genere dos claves para la
        # misma ruta (con y sin prefijo \\?\) según exista el archivo.
        clave = os.path.normcase(os.path.abspath(str(path)))
        with self._locks_guard:
            lock = self._locks.get(clave)
            if lock is None:
                lock = threading.RLock()
                self._locks[clave] = lock
        with lock:
            yield

    @contextmanager
    def cache_lecturas(self) -> Iterator["Vault"]:
        """Lee alimentos y recetas una sola vez durante una operación.

        Se usa en pantallas y reportes que calculan muchos items: evita
        releer los mismos Markdown por cada alimento. No persiste entre
        operaciones para no mostrar datos viejos si el usuario edita la
        bóveda con otro programa.
        """
        self._cache_depth += 1
        try:
            yield self
        finally:
            self._cache_depth -= 1
            if self._cache_depth == 0:
                self._cache_alimentos = None
                self._cache_recetas = None

    # --- rutas base ---
    @property
    def perfil_path(self) -> Path:
        return self.data_dir / "01-Perfil" / "perfil.md"

    @property
    def objetivos_path(self) -> Path:
        return self.data_dir / "01-Perfil" / "objetivos.md"

    @property
    def actividad_path(self) -> Path:
        return self.data_dir / "01-Perfil" / "actividad.md"

    @property
    def alimentos_path(self) -> Path:
        return self.data_dir / "02-Alimentos" / "alimentos-habituales.md"

    @property
    def recetas_path(self) -> Path:
        return self.data_dir / "02-Alimentos" / "recetas.md"

    def _read_typed(self, path: Path, model: type, default: Any = None) -> Any:
        if not path.exists():
            return default
        try:
            text = read_text(path)
            meta, _ = frontmatter.parse(text)
            meta_limpio = {k: v for k, v in meta.items() if k not in self._META_IGNORADAS}
            return model(**meta_limpio)
        except Exception as exc:
            raise VaultError(f"No se pudo leer {path}: {exc}") from exc

    def _write_typed(self, path: Path, model: Any) -> Path:
        with self.bloqueo_escritura(path):
            try:
                if path.exists():
                    backup_file(path, self.backup_root, self._root_for_backup)
                meta = _meta_plana(model.model_dump(mode="json"))
                text = frontmatter.dump(meta, "")
                atomic_write_text(path, text)
            except Exception as exc:
                raise VaultError(f"No se pudo escribir {path}: {exc}") from exc
        return path

    # --- perfil ---
    def read_perfil(self) -> Perfil | None:
        path = self.perfil_path
        if not path.exists():
            return None
        try:
            text = read_text(path)
            meta, _ = frontmatter.parse(text)
            # Si faltan los campos mínimos, el perfil no está configurado.
            if not all(k in meta for k in ("edad", "peso_kg", "altura_cm")):
                return None
            meta_limpio = {k: v for k, v in meta.items() if k not in self._META_IGNORADAS}
            return Perfil(**meta_limpio)
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(f"No se pudo leer {path}: {exc}") from exc

    def write_perfil(self, perfil: Perfil) -> Path:
        return self._write_typed(self.perfil_path, perfil)

    # --- objetivos ---
    def read_objetivos(self) -> Objetivos | None:
        return self._read_typed(self.objetivos_path, Objetivos)

    def write_objetivos(self, obj: Objetivos) -> Path:
        return self._write_typed(self.objetivos_path, obj)

    # --- actividad ---
    def read_actividad(self) -> ActividadHabitual | None:
        return self._read_typed(self.actividad_path, ActividadHabitual)

    def write_actividad(self, act: ActividadHabitual) -> Path:
        return self._write_typed(self.actividad_path, act)

    # --- alimentos ---
    def read_alimentos(self) -> list[Alimento]:
        if self._cache_depth and self._cache_alimentos is not None:
            return list(self._cache_alimentos)
        if not self.alimentos_path.exists():
            return []
        try:
            text = read_text(self.alimentos_path)
            _, body = frontmatter.parse(text)
            raw = _parse_items(body)
            alimentos = [Alimento(**r) for r in raw]
            if self._cache_depth:
                self._cache_alimentos = alimentos
            return list(alimentos)
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(f"No se pudieron leer alimentos: {exc}") from exc

    def write_alimentos(self, lista: list[Alimento]) -> Path:
        for alimento in lista:
            try:
                validar_unidad_base(alimento.unidad_base)
            except ValueError as exc:
                raise VaultError(str(exc)) from exc
        with self.bloqueo_escritura(self.alimentos_path):
            try:
                if self.alimentos_path.exists():
                    backup_file(
                        self.alimentos_path, self.backup_root, self._root_for_backup
                    )
                    self._copia_antes_de_nutrientes(lista)
                body = "# Alimentos habituales\n\n" + _dump_items(
                    [a.model_dump(mode="json") for a in lista]
                )
                atomic_write_text(self.alimentos_path, body)
            except Exception as exc:
                raise VaultError(
                    f"No se pudieron escribir alimentos: {exc}"
                ) from exc
            finally:
                self._cache_alimentos = None
        return self.alimentos_path

    def _copia_antes_de_nutrientes(self, lista: list[Alimento]) -> None:
        """Copia permanente del último archivo que abre la versión 0.3.0.

        Las versiones hasta la 0.3.0 no leen sodio, potasio, etc. Antes de
        escribirlos por primera vez se guarda el archivo tal como estaba,
        fuera de las copias diarias, que se borran a los 7 días.
        """
        def tiene(alimentos: list[Alimento]) -> bool:
            return any(
                getattr(a, c) is not None for a in alimentos for c in CAMPOS_EXTRA_POR_100
            )

        destino = self.backup_root / "antes-de-nutrientes" / self.alimentos_path.name
        if destino.exists() or not tiene(lista):
            return
        texto = read_text(self.alimentos_path)
        _, cuerpo = frontmatter.parse(texto)
        if any(c in r for r in _parse_items(cuerpo) for c in CAMPOS_EXTRA_POR_100):
            return
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.alimentos_path, destino)

    def add_alimento(self, a: Alimento) -> Path:
        with self.bloqueo_escritura(self.alimentos_path):
            actuales = self.read_alimentos()
            if any(x.id == a.id for x in actuales):
                raise DuplicateIdError(f"Ya existe un alimento con id {a.id!r}")
            actuales.append(a)
            return self.write_alimentos(actuales)

    def get_alimento(self, id_: str) -> Alimento | None:
        for a in self.read_alimentos():
            if a.id == id_:
                return a
        return None

    def remove_alimento(self, id_: str) -> bool:
        with self.bloqueo_escritura(self.alimentos_path):
            actuales = self.read_alimentos()
            nuevas = [a for a in actuales if a.id != id_]
            if len(nuevas) == len(actuales):
                return False
            self.write_alimentos(nuevas)
            return True

    # --- recetas ---
    def _parse_recetas_body(self, body: str) -> list[dict[str, Any]]:
        """Parsea recetas.md con '## <id>', '### Ingredientes' y '#### ing-N'."""
        recetas: list[dict[str, Any]] = []
        lines = body.splitlines()
        i = 0
        n = len(lines)
        current: dict[str, Any] | None = None
        current_ing: dict[str, Any] | None = None
        mode: str = "none"

        def _flush_ing() -> None:
            nonlocal current_ing
            if current is not None and current_ing is not None:
                current["ingredientes"].append(current_ing)
                current_ing = None

        def _flush_receta() -> None:
            nonlocal current
            _flush_ing()
            if current is not None:
                recetas.append(current)
                current = None

        while i < n:
            line = lines[i]

            if line.startswith("## "):
                _flush_receta()
                rec_id = line[3:].strip()
                if not rec_id:
                    raise VaultError("Receta con '## ' sin id.")
                current = {"id": rec_id, "ingredientes": []}
                mode = "receta_meta"
                i += 1
                continue

            if line.strip() == "### Ingredientes":
                if current is None:
                    raise VaultError("'### Ingredientes' sin receta previa.")
                _flush_ing()
                mode = "ingredientes"
                i += 1
                continue

            if line.startswith("#### "):
                if current is None:
                    raise VaultError("'#### ' sin receta previa.")
                if mode not in ("ingredientes", "ing_item"):
                    raise VaultError("'#### ' fuera de sección de ingredientes.")
                _flush_ing()
                current_ing = {"_order": line[5:].strip()}
                mode = "ing_item"
                i += 1
                continue

            if line.strip() == "```yaml":
                i += 1
                block_lines: list[str] = []
                while i < n and lines[i].strip() != "```":
                    block_lines.append(lines[i])
                    i += 1
                if i >= n:
                    raise VaultError("Bloque ```yaml sin cierre.")
                i += 1
                block_text = "---\n" + "\n".join(block_lines) + "\n---\n"
                meta, _ = frontmatter.parse(block_text)

                if mode == "receta_meta" and current is not None:
                    current.update(meta)
                    mode = "ingredientes"
                elif mode == "ing_item" and current_ing is not None:
                    current_ing.update(meta)
                else:
                    raise VaultError(
                        f"Bloque ```yaml inesperado en modo {mode!r}."
                    )
                continue

            i += 1

        _flush_receta()
        return recetas

    def _dump_recetas_body(self, recetas: list[Receta]) -> str:
        """Serializa recetas con ingredientes en sub-secciones."""
        out: list[str] = ["# Recetas", ""]
        for r in recetas:
            out.append(f"## {r.id}")
            out.append("")
            out.append("```yaml")
            meta = {
                "nombre": r.nombre,
                "rendimiento_porciones": r.rendimiento_porciones,
                "notas": r.notas,
            }
            # Solo con valor: así las recetas de siempre se escriben igual.
            meta.update({
                c: v for c in _CAMPOS_ESTIMACION if (v := getattr(r, c)) not in (None, [])
            })
            block = frontmatter.dump(_meta_plana(meta), "")
            inner = block.splitlines()
            inner = inner[1:-1] if inner and inner[0] == "---" else inner
            out.extend(inner)
            out.append("```")
            out.append("")
            out.append("### Ingredientes")
            out.append("")
            for idx, ing in enumerate(r.ingredientes, start=1):
                out.append(f"#### ing-{idx}")
                out.append("")
                out.append("```yaml")
                ing_meta = {
                    "alimento_id": ing.alimento_id,
                    "cantidad": ing.cantidad,
                    "unidad": ing.unidad.value,
                }
                ing_meta.update({
                    c: v for c in _CAMPOS_RANGO if (v := getattr(ing, c)) is not None
                })
                block = frontmatter.dump(ing_meta, "")
                inner = block.splitlines()
                inner = inner[1:-1] if inner and inner[0] == "---" else inner
                out.extend(inner)
                out.append("```")
                out.append("")
        return "\n".join(out)

    def read_recetas(self) -> list[Receta]:
        if self._cache_depth and self._cache_recetas is not None:
            return list(self._cache_recetas)
        if not self.recetas_path.exists():
            return []
        try:
            text = read_text(self.recetas_path)
            _, body = frontmatter.parse(text)
            raw = self._parse_recetas_body(body)
            result: list[Receta] = []
            for r in raw:
                ingredients_raw = r.pop("ingredientes", [])
                ingredients: list[IngredienteReceta] = []
                for ing in ingredients_raw:
                    ing.pop("_order", None)
                    ingredients.append(IngredienteReceta(**ing))
                for c in _CAMPOS_LISTA:
                    if isinstance(r.get(c), str):
                        r[c] = json.loads(r[c])
                result.append(Receta(ingredientes=ingredients, **r))
            if self._cache_depth:
                self._cache_recetas = result
            return list(result)
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(f"No se pudieron leer recetas: {exc}") from exc

    def write_recetas(self, lista: list[Receta]) -> Path:
        with self.bloqueo_escritura(self.recetas_path):
            try:
                if self.recetas_path.exists():
                    backup_file(
                        self.recetas_path, self.backup_root, self._root_for_backup
                    )
                    self._copia_antes_de_estimaciones(lista)
                body = self._dump_recetas_body(lista)
                atomic_write_text(self.recetas_path, body)
            except Exception as exc:
                raise VaultError(
                    f"No se pudieron escribir recetas: {exc}"
                ) from exc
            finally:
                self._cache_recetas = None
        return self.recetas_path

    def _copia_antes_de_estimaciones(self, lista: list[Receta]) -> None:
        """Copia permanente del último archivo de recetas que abre la 0.3.0."""
        def tiene(recetas: list[Receta]) -> bool:
            return any(
                getattr(r, c) not in (None, []) for r in recetas for c in _CAMPOS_ESTIMACION
            )

        destino = self.backup_root / "antes-de-estimaciones" / self.recetas_path.name
        if destino.exists() or not tiene(lista) or tiene(self.read_recetas()):
            return
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.recetas_path, destino)

    def add_receta(self, r: Receta) -> Path:
        with self.bloqueo_escritura(self.recetas_path):
            actuales = self.read_recetas()
            if any(x.id == r.id for x in actuales):
                raise DuplicateIdError(f"Ya existe una receta con id {r.id!r}")
            actuales.append(r)
            return self.write_recetas(actuales)

    def get_receta(self, id_: str) -> Receta | None:
        for r in self.read_recetas():
            if r.id == id_:
                return r
        return None

    def remove_receta(self, id_: str) -> bool:
        with self.bloqueo_escritura(self.recetas_path):
            actuales = self.read_recetas()
            nuevas = [r for r in actuales if r.id != id_]
            if len(nuevas) == len(actuales):
                return False
            self.write_recetas(nuevas)
            return True

    # --- registro diario ---
    def _registro_dir(self, d: date) -> Path:
        return self.data_dir / "03-Registros" / f"{d.year:04d}" / _month_dir(d)

    def registro_path(self, d: date) -> Path:
        return self._registro_dir(d) / f"{d.isoformat()}.md"

    def read_registro(self, d: date) -> RegistroDiario | None:
        path = self.registro_path(d)
        if not path.exists():
            return None
        try:
            text = read_text(path)
            meta, body = frontmatter.parse(text)

            # Validar fecha del frontmatter contra el nombre del archivo
            fecha_str = meta.pop("fecha", None)
            if fecha_str is None:
                raise VaultError(f"Falta 'fecha' en {path}")
            try:
                fecha_meta = date.fromisoformat(str(fecha_str))
            except ValueError as exc:
                raise VaultError(f"Fecha inválida en {path}: {fecha_str!r}") from exc
            if fecha_meta != d:
                raise VaultError(
                    f"La fecha del frontmatter ({fecha_meta}) no coincide "
                    f"con el nombre del archivo ({d})."
                )

            # Actividad opcional en frontmatter como actividad_<campo>
            act_fields: dict[str, Any] = {}
            for k in list(meta.keys()):
                if k.startswith("actividad_"):
                    act_fields[k[len("actividad_"):]] = meta.pop(k)
            actividad = ActividadHabitual(**act_fields) if act_fields else None

            dia_fields: dict[str, Any] = {}
            for k in list(meta.keys()):
                if k.startswith("dia_"):
                    dia_fields[k[len("dia_"):]] = meta.pop(k)
            actividad_dia = ActividadDia(**dia_fields) if dia_fields else None

            observaciones = meta.pop("observaciones", None)
            meta.pop("tipo", None)
            if meta:
                raise VaultError(f"Claves desconocidas en {path}: {sorted(meta)}")

            # Items en el cuerpo como '## item-N' + bloque yaml
            raw_items = _parse_items(body)
            items: list[ItemComida] = []
            for r in raw_items:
                r.pop("id", None)
                items.append(ItemComida(**r))

            return RegistroDiario(
                fecha=d,
                items=items,
                actividad=actividad,
                actividad_dia=actividad_dia,
                observaciones=observaciones,
            )
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(f"No se pudo leer registro {d}: {exc}") from exc

    def write_registro(self, reg: RegistroDiario) -> Path:
        path = self.registro_path(reg.fecha)
        with self.bloqueo_escritura(path):
            return self._write_registro_sin_bloqueo(reg, path)

    def _write_registro_sin_bloqueo(
        self, reg: RegistroDiario, path: Path
    ) -> Path:
        try:
            if path.exists():
                backup_file(path, self.backup_root, self._root_for_backup)

            meta: dict[str, Any] = {
                "tipo": "registro",
                "fecha": reg.fecha.isoformat(),
            }
            if reg.observaciones:
                meta["observaciones"] = reg.observaciones
            if reg.actividad is not None:
                for k, v in reg.actividad.model_dump(exclude_none=True).items():
                    meta[f"actividad_{k}"] = v
            if reg.actividad_dia is not None:
                for k, v in reg.actividad_dia.model_dump(exclude_none=True).items():
                    meta[f"dia_{k}"] = v

            body_lines: list[str] = [f"# Registro {reg.fecha.isoformat()}", ""]
            for idx, item in enumerate(reg.items, start=1):
                body_lines.append(f"## item-{idx}")
                body_lines.append("")
                body_lines.append("```yaml")
                item_meta = _meta_plana(
                    item.model_dump(mode="json", exclude_none=True)
                )
                block = frontmatter.dump(item_meta, "")
                inner = block.splitlines()
                inner = inner[1:-1] if inner and inner[0] == "---" else inner
                body_lines.extend(inner)
                body_lines.append("```")
                body_lines.append("")

            body = "\n".join(body_lines)
            text = frontmatter.dump(meta, body)
            atomic_write_text(path, text)
        except Exception as exc:
            raise VaultError(f"No se pudo escribir registro {reg.fecha}: {exc}") from exc
        return path

    def list_registros(self, desde: date, hasta: date) -> list[date]:
        """Devuelve fechas con archivo de registro dentro de [desde, hasta]."""
        if hasta < desde:
            return []
        root = self.data_dir / "03-Registros"
        if not root.exists():
            return []
        fechas: set[date] = set()
        for p in root.rglob("*.md"):
            try:
                d = date.fromisoformat(p.stem)
            except ValueError:
                continue
            if desde <= d <= hasta:
                fechas.add(d)
        return sorted(fechas)

    # --- reportes ---
    @property
    def reportes_dir(self) -> Path:
        return self.data_dir / "04-Reportes"

    def _reporte_diario_path(self, d: date) -> Path:
        return self.reportes_dir / "diarios" / f"{d.isoformat()}.md"

    def _reporte_semanal_path(self, anio: int, semana: int) -> Path:
        return self.reportes_dir / "semanales" / f"{anio:04d}-W{semana:02d}.md"

    def _reporte_mensual_path(self, anio: int, mes: int) -> Path:
        return self.reportes_dir / "mensuales" / f"{anio:04d}-{mes:02d}.md"

    def write_reporte_diario(self, r: ReporteDiario) -> Path:
        path = self._reporte_diario_path(r.fecha)
        if path.exists():
            backup_file(path, self.backup_root, self._root_for_backup)
        meta = {
            "tipo": "reporte-diario",
            "fecha": r.fecha.isoformat(),
            "fuente": r.fuente.value,
        }
        lines = [f"# Reporte diario {r.fecha.isoformat()}", ""]
        if r.items:
            lines.append("## Items")
            lines.append("")
            lines.append("| # | Ref | Cantidad | Etiqueta | Kcal | Prot | Grasa | Carb |")
            lines.append("|---|-----|----------|----------|------|------|-------|------|")

            def _v(x):
                return "—" if x is None else f"{x:.1f}"

            for it in r.items:
                lines.append(
                    f"| {it.indice} | {it.ref_tipo}:{it.ref_id} | "
                    f"{it.cantidad:g} {it.unidad.value} | {it.etiqueta or '—'} | "
                    f"{_v(it.kcal)} | {_v(it.proteina_g)} | "
                    f"{_v(it.grasa_g)} | {_v(it.carbo_g)} |"
                )
            lines.append("")
        lines.append("## Totales")
        lines.append("")
        lines.append("| Nutriente | Valor |")
        lines.append("|-----------|-------|")

        def _tv(x):
            return "—" if x is None else f"{x:.1f}"

        lines.append(f"| Kcal | {_tv(r.totales.kcal)} |")
        lines.append(f"| Proteína (g) | {_tv(r.totales.proteina_g)} |")
        lines.append(f"| Grasa (g) | {_tv(r.totales.grasa_g)} |")
        lines.append(f"| Carbohidratos (g) | {_tv(r.totales.carbo_g)} |")
        lines.extend(_lineas_extras(r.cobertura))
        lines.append("")
        lines.append("## Balance")
        lines.append("")
        lines.append("| Concepto | Valor |")
        lines.append("|----------|-------|")
        lines.append(f"| Consumo (kcal) | {_tv(r.balance.consumo_kcal)} |")
        lines.append(f"| Gasto (kcal) | {_tv(r.balance.gasto_kcal)} |")
        lines.append(f"| Balance (kcal) | {_tv(r.balance.balance_kcal)} |")
        lines.append(f"| Fuente | {r.balance.fuente.value} |")
        if r.notas:
            lines.append("")
            lines.append("## Notas")
            lines.append("")
            for n in r.notas:
                lines.append(f"- {n}")
        lines.extend(_lineas_datos_reporte(r))
        body = "\n".join(lines) + "\n"
        text = frontmatter.dump(meta, body)
        atomic_write_text(path, text)
        return path

    def read_reporte_diario(self, d: date) -> ReporteDiario | None:
        path = self._reporte_diario_path(d)
        if not path.exists():
            return None
        try:
            data = _leer_datos_reporte(read_text(path))
            reporte = ReporteDiario.model_validate(data)
            if reporte.fecha != d:
                raise VaultError(
                    f"El reporte guardado es de {reporte.fecha} y se pidió {d}."
                )
            return reporte
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(f"No se pudo leer el reporte diario {d}: {exc}") from exc

    def write_reporte_semanal(self, r: ReporteSemanal) -> Path:
        # Semana ISO
        iso = r.desde.isocalendar()
        anio, semana = iso[0], iso[1]
        path = self._reporte_semanal_path(anio, semana)
        if path.exists():
            backup_file(path, self.backup_root, self._root_for_backup)
        meta = {
            "tipo": "reporte-semanal",
            "desde": r.desde.isoformat(),
            "hasta": r.hasta.isoformat(),
            "anio": anio,
            "semana": semana,
            "dias_con_datos": r.dias_con_datos,
            "dias_sin_datos": r.dias_sin_datos,
            "dias_entrenados": r.dias_entrenados,
            "fuente": r.fuente.value,
        }
        lines = [f"# Reporte semanal {anio}-W{semana:02d}", ""]
        lines.append(f"Rango: {r.desde.isoformat()} a {r.hasta.isoformat()}")
        lines.append("")
        lines.append("## Resumen")
        lines.append("")
        lines.append(f"- Días con datos: {r.dias_con_datos}")
        lines.append(f"- Días sin datos: {r.dias_sin_datos}")
        lines.append(f"- Días entrenados: {r.dias_entrenados}")
        lines.append(f"- Fuente: {r.fuente.value}")
        lines.append("")
        lines.append("## Promedios")
        lines.append("")
        lines.append("| Nutriente | Valor |")
        lines.append("|-----------|-------|")

        def _tv(x):
            return "—" if x is None else f"{x:.1f}"

        lines.append(f"| Kcal | {_tv(r.promedios.kcal)} |")
        lines.append(f"| Proteína (g) | {_tv(r.promedios.proteina_g)} |")
        lines.append(f"| Grasa (g) | {_tv(r.promedios.grasa_g)} |")
        lines.append(f"| Carbohidratos (g) | {_tv(r.promedios.carbo_g)} |")
        lines.extend(_lineas_extras(r.cobertura, singular="día", plural="días"))
        lines.append("")
        lines.append("## Balance promedio")
        lines.append("")
        lines.append("| Concepto | Valor |")
        lines.append("|----------|-------|")
        lines.append(f"| Consumo (kcal) | {_tv(r.balance_promedio.consumo_kcal)} |")
        lines.append(f"| Gasto (kcal) | {_tv(r.balance_promedio.gasto_kcal)} |")
        lines.append(f"| Balance (kcal) | {_tv(r.balance_promedio.balance_kcal)} |")
        lines.append(f"| Fuente | {r.balance_promedio.fuente.value} |")
        if r.comparacion_kcal is not None:
            lines.append("")
            lines.append("## Comparación con semana anterior")
            lines.append("")
            lines.append(
                f"- Actual: {_tv(r.comparacion_kcal.valor_actual)} kcal"
            )
            lines.append(
                f"- Anterior: {_tv(r.comparacion_kcal.valor_anterior)} kcal"
            )
            lines.append(
                f"- Diferencia: {_tv(r.comparacion_kcal.diferencia)} kcal"
            )
        if r.notas:
            lines.append("")
            lines.append("## Notas")
            lines.append("")
            for n in r.notas:
                lines.append(f"- {n}")
        lines.extend(_lineas_datos_reporte(r))
        body = "\n".join(lines) + "\n"
        text = frontmatter.dump(meta, body)
        atomic_write_text(path, text)
        return path

    def read_reporte_semanal(self, anio: int, semana: int) -> ReporteSemanal | None:
        path = self._reporte_semanal_path(anio, semana)
        if not path.exists():
            return None
        try:
            data = _leer_datos_reporte(read_text(path))
            reporte = ReporteSemanal.model_validate(data)
            iso = reporte.desde.isocalendar()
            if (iso[0], iso[1]) != (anio, semana):
                raise VaultError(
                    f"El reporte guardado es de {iso[0]}-W{iso[1]:02d} "
                    f"y se pidió {anio}-W{semana:02d}."
                )
            return reporte
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(
                f"No se pudo leer el reporte semanal {anio}-W{semana:02d}: {exc}"
            ) from exc

    def write_reporte_mensual(self, r: ReporteMensual) -> Path:
        anio = r.desde.year
        mes = r.desde.month
        path = self._reporte_mensual_path(anio, mes)
        if path.exists():
            backup_file(path, self.backup_root, self._root_for_backup)
        meta = {
            "tipo": "reporte-mensual",
            "desde": r.desde.isoformat(),
            "hasta": r.hasta.isoformat(),
            "anio": anio,
            "mes": mes,
            "dias_con_datos": r.dias_con_datos,
            "dias_sin_datos": r.dias_sin_datos,
            "dias_entrenados": r.dias_entrenados,
            "consistencia_pct": r.consistencia_pct,
            "fuente": r.fuente.value,
        }
        lines = [f"# Reporte mensual {anio}-{mes:02d}", ""]
        lines.append(f"Rango: {r.desde.isoformat()} a {r.hasta.isoformat()}")
        lines.append("")
        lines.append("## Resumen")
        lines.append("")
        lines.append(f"- Días con datos: {r.dias_con_datos}")
        lines.append(f"- Días sin datos: {r.dias_sin_datos}")
        lines.append(f"- Días entrenados: {r.dias_entrenados}")
        if r.consistencia_pct is not None:
            lines.append(f"- Consistencia: {r.consistencia_pct:.1f}%")
        lines.append(f"- Fuente: {r.fuente.value}")
        lines.append("")
        lines.append("## Promedios")
        lines.append("")
        lines.append("| Nutriente | Valor |")
        lines.append("|-----------|-------|")

        def _tv(x):
            return "—" if x is None else f"{x:.1f}"

        lines.append(f"| Kcal | {_tv(r.promedios.kcal)} |")
        lines.append(f"| Proteína (g) | {_tv(r.promedios.proteina_g)} |")
        lines.append(f"| Grasa (g) | {_tv(r.promedios.grasa_g)} |")
        lines.append(f"| Carbohidratos (g) | {_tv(r.promedios.carbo_g)} |")
        lines.extend(_lineas_extras(r.cobertura, singular="día", plural="días"))
        lines.append("")
        lines.append("## Balance promedio")
        lines.append("")
        lines.append("| Concepto | Valor |")
        lines.append("|----------|-------|")
        lines.append(f"| Consumo (kcal) | {_tv(r.balance_promedio.consumo_kcal)} |")
        lines.append(f"| Gasto (kcal) | {_tv(r.balance_promedio.gasto_kcal)} |")
        lines.append(f"| Balance (kcal) | {_tv(r.balance_promedio.balance_kcal)} |")
        lines.append(f"| Fuente | {r.balance_promedio.fuente.value} |")
        if r.comparacion_kcal is not None:
            lines.append("")
            lines.append("## Comparación con mes anterior")
            lines.append("")
            lines.append(
                f"- Actual: {_tv(r.comparacion_kcal.valor_actual)} kcal"
            )
            lines.append(
                f"- Anterior: {_tv(r.comparacion_kcal.valor_anterior)} kcal"
            )
            lines.append(
                f"- Diferencia: {_tv(r.comparacion_kcal.diferencia)} kcal"
            )
        if r.notas:
            lines.append("")
            lines.append("## Notas")
            lines.append("")
            for n in r.notas:
                lines.append(f"- {n}")
        lines.extend(_lineas_datos_reporte(r))
        body = "\n".join(lines) + "\n"
        text = frontmatter.dump(meta, body)
        atomic_write_text(path, text)
        return path

    def read_reporte_mensual(self, anio: int, mes: int) -> ReporteMensual | None:
        path = self._reporte_mensual_path(anio, mes)
        if not path.exists():
            return None
        try:
            data = _leer_datos_reporte(read_text(path))
            reporte = ReporteMensual.model_validate(data)
            if (reporte.desde.year, reporte.desde.month) != (anio, mes):
                raise VaultError(
                    f"El reporte guardado es de {reporte.desde.year}-"
                    f"{reporte.desde.month:02d} y se pidió {anio}-{mes:02d}."
                )
            return reporte
        except VaultError:
            raise
        except Exception as exc:
            raise VaultError(
                f"No se pudo leer el reporte mensual {anio}-{mes:02d}: {exc}"
            ) from exc