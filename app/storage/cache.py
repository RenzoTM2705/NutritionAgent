"""Caché en disco de la investigación (SQLite de la biblioteca estándar).

Solo guarda documentos públicos ya recuperados. La consulta se guarda como
resumen criptográfico, nunca en claro, y vive en el perfil local del usuario,
fuera de la bóveda. Un fallo de la caché nunca impide investigar.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

DIA = 86400
CADUCIDAD = {"literatura": 30 * DIA, "web": 7 * DIA}
CADUCIDAD_VACIO = DIA


class CacheInvestigacion:
    def __init__(self, ruta: Path, *, reloj: Callable[[], float] = time.time) -> None:
        self.ruta = ruta
        self._reloj = reloj

    def _abrir(self) -> sqlite3.Connection:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.ruta, timeout=3)
        try:
            con.execute("CREATE TABLE IF NOT EXISTS cache (clave TEXT PRIMARY KEY, valor TEXT, caduca REAL)")
        except sqlite3.Error:
            con.close()
            raise
        return con

    @staticmethod
    def _clave(tipo: str, partes: tuple[Any, ...]) -> str:
        crudo = json.dumps([tipo, *partes], ensure_ascii=False)
        return hashlib.sha256(crudo.casefold().encode("utf-8")).hexdigest()

    def leer(self, tipo: str, *partes: Any) -> Optional[list[dict[str, Any]]]:
        try:
            with closing(self._abrir()) as con:
                fila = con.execute(
                    "SELECT valor FROM cache WHERE clave = ? AND caduca > ?",
                    (self._clave(tipo, partes), self._reloj()),
                ).fetchone()
            return json.loads(fila[0]) if fila else None
        except (sqlite3.Error, OSError, ValueError) as exc:
            self._apartar(exc)
            return None

    def guardar(self, tipo: str, *partes: Any, valor: list[dict[str, Any]]) -> None:
        ahora = self._reloj()
        dura = CADUCIDAD[tipo] if valor else CADUCIDAD_VACIO
        try:
            with closing(self._abrir()) as con, con:
                con.execute("DELETE FROM cache WHERE caduca <= ?", (ahora,))
                con.execute(
                    "INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                    (self._clave(tipo, partes), json.dumps(valor, ensure_ascii=False), ahora + dura),
                )
        except (sqlite3.Error, OSError) as exc:
            self._apartar(exc)

    def total(self) -> int:
        if not self.ruta.exists():
            return 0
        try:
            with closing(self._abrir()) as con:
                return int(
                    con.execute("SELECT COUNT(*) FROM cache WHERE caduca > ?", (self._reloj(),)).fetchone()[0]
                )
        except (sqlite3.Error, OSError):
            return 0

    def vaciar(self) -> None:
        """Borra el archivo entero, para que no queden restos en páginas libres."""
        self.ruta.unlink(missing_ok=True)

    def _apartar(self, exc: Exception) -> None:
        logger.warning("Caché de investigación no disponible: %s", exc)
        if isinstance(exc, sqlite3.DatabaseError) and not isinstance(exc, sqlite3.OperationalError):
            try:  # archivo dañado: solo contiene copias, se puede rehacer
                self.vaciar()
            except OSError:
                logger.debug("No se pudo borrar la caché dañada", exc_info=True)
