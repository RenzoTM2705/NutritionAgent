"""Instalar, activar, actualizar y quitar extensiones.

El paquete se guarda tal cual en la carpeta local de la app y se vuelve a
comprobar cada vez que se carga. Las respuestas del usuario son datos suyos:
viven en su bóveda y no se borran al quitar la extensión.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Optional

from app.extensions.paquete import EXTENSION, ExtensionError, Paquete, leer_paquete, version
from app.extensions.reglas import MotorReglas
from app.models.domain import Perfil
from app.storage import frontmatter
from app.storage.fs import atomic_write_text, ensure_dir

logger = logging.getLogger(__name__)
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")


class GestorExtensiones:
    def __init__(self, carpeta: Path, carpeta_datos: Callable[[], Path]) -> None:
        self._carpeta = carpeta
        self._carpeta_datos = carpeta_datos
        self._paquetes: Optional[dict[str, Paquete]] = None
        self._danadas: dict[str, str] = {}

    # --- archivos ---
    def _ruta(self, id_: str) -> Path:
        if not _ID.match(str(id_)):
            raise ExtensionError("Identificador de extensión no válido.")
        return self._carpeta / f"{id_}{EXTENSION}"

    def _ruta_respuestas(self, id_: str) -> Path:
        self._ruta(id_)
        return self._carpeta_datos() / "05-Extensiones" / f"{id_}.md"

    def _estado(self) -> dict[str, dict[str, Any]]:
        """``{id: {"activa": bool, "sha256": str}}``."""
        try:
            datos = json.loads((self._carpeta / "estado.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logger.warning("No se pudo leer el estado de las extensiones")
            return {}
        return {k: v for k, v in datos.items() if isinstance(v, dict)} if isinstance(datos, dict) else {}

    def _guardar_estado(self, estado: dict[str, dict[str, Any]]) -> None:
        atomic_write_text(self._carpeta / "estado.json", json.dumps(estado, indent=2))

    def _instaladas(self) -> dict[str, Paquete]:
        if self._paquetes is None:
            paquetes, self._danadas = {}, {}
            estado = self._estado()
            presentes = {r.stem: r for r in sorted(self._carpeta.glob(f"*{EXTENSION}"))}
            for id_ in sorted({*presentes, *estado}):
                try:
                    if id_ not in presentes:
                        raise ExtensionError("Falta el archivo de la extensión.")
                    p = leer_paquete(presentes[id_].read_bytes())
                    if p.id != id_ or p.sha256 != estado.get(id_, {}).get("sha256"):
                        raise ExtensionError("El archivo cambió desde que se instaló.")
                    paquetes[id_] = p
                except (OSError, ExtensionError) as exc:
                    # No se calla: sus límites han dejado de vigilarse.
                    logger.warning("Extensión %s no cargada: %s", id_, exc)
                    self._danadas[id_] = str(exc)
            self._paquetes = paquetes
        return self._paquetes

    def _existente(self, id_: str) -> Paquete:
        p = self._instaladas().get(id_)
        if p is None:
            raise ExtensionError("Esa extensión no está instalada.")
        return p

    def activa(self, id_: str) -> bool:
        return self._estado().get(id_, {}).get("activa") is True

    # --- consultas ---
    def listar(self, perfil: Optional[Perfil] = None) -> dict[str, Any]:
        paquetes = self._instaladas()

        def sin_aplicar(p: Paquete) -> list[dict[str, str]]:
            """Reglas que no se vigilan porque falta un dato."""
            textos = {r.id: p.textos.mensajes[r.texto] for r in p.reglas}
            motor = MotorReglas([p], perfil, {p.id: self.respuestas(p)})
            return [{"texto": textos[x.regla], "falta": x.falta} for x in motor.pendientes]

        return {
            "extensiones": [
                {**self.ficha(p), "sin_aplicar": sin_aplicar(p)} for p in paquetes.values()
            ],
            "danadas": [{"id": k, "error": v} for k, v in self._danadas.items()],
        }

    def ficha(self, p: Paquete) -> dict[str, Any]:
        """Todo lo que el usuario necesita para decidir y configurarla."""
        actual = self._instaladas().get(p.id)
        respuestas = self.respuestas(p)
        return {
            **p.manifiesto.model_dump(mode="json"),
            "sha256": p.sha256,
            "oficial": p.oficial,
            "activa": self.activa(p.id),
            "aceptada": self._estado().get(p.id, {}).get("aceptada"),
            "version_instalada": actual.manifiesto.version if actual else None,
            "preguntas": [
                {
                    "id": q.id, "texto": p.textos.mensajes[q.texto], "respuesta": q.respuesta,
                    "ayuda": p.textos.mensajes[q.ayuda] if q.ayuda else None,
                    "opciones": q.opciones, "unidad": q.unidad,
                    "minimo": q.minimo, "maximo": q.maximo, "valor": respuestas.get(q.id),
                }
                for q in p.preguntas.values()
            ],
            "reglas": [
                {
                    "id": r.id, "tipo": r.tipo, "texto": p.textos.mensajes[r.texto],
                    "fuente": p.fuentes[r.fuente].model_dump(mode="json"),
                }
                for r in p.reglas if r.tipo != "preguntar"
            ],
            "guia": [
                {**a.model_dump(mode="json"), "fuente": p.fuentes[a.fuente].model_dump(mode="json")}
                for a in p.textos.guia
            ],
        }

    # --- cambios ---
    def revisar(self, contenido: bytes) -> dict[str, Any]:
        """Comprueba un paquete y lo describe. No instala nada."""
        return self.ficha(leer_paquete(contenido))

    def instalar(self, contenido: bytes, sha256: str) -> dict[str, Any]:
        """Instala o actualiza. ``sha256`` es el del paquete que se revisó."""
        p = leer_paquete(contenido)
        if p.sha256 != sha256:
            raise ExtensionError("El archivo no es el que revisaste.")
        actual = self._instaladas().get(p.id)
        if actual and version(p.manifiesto.version) < version(actual.manifiesto.version):
            raise ExtensionError(
                f"Ya tienes una versión más nueva ({actual.manifiesto.version}). "
                "Quítala antes si quieres volver a esta."
            )
        ruta = self._ruta(p.id)
        ensure_dir(self._carpeta)
        temporal = ruta.with_suffix(".tmp")
        temporal.write_bytes(contenido)
        temporal.replace(ruta)
        estado = self._estado()
        # Recién instalada queda inactiva; al actualizar conserva su estado.
        previo = estado.get(p.id, {}) if actual else {}
        # Si cambia el aviso que se aceptó, hay que volver a leerlo y aceptarlo.
        mismo = bool(actual) and actual.manifiesto.alcance == p.manifiesto.alcance
        aceptada = previo.get("aceptada") if mismo else None
        activa = previo.get("activa") is True and (not p.manifiesto.salud or bool(aceptada))
        estado[p.id] = {"activa": activa, "sha256": p.sha256, "aceptada": aceptada}
        self._guardar_estado(estado)
        self._paquetes = None
        return self.ficha(p)

    def activar(self, id_: str, activa: bool, acepto: bool = False) -> dict[str, Any]:
        """Las de salud solo se activan si se aceptó su aviso alguna vez."""
        p = self._existente(id_)
        estado = self._estado()
        aceptada = estado.get(id_, {}).get("aceptada")
        if activa and p.manifiesto.salud and not aceptada:
            if acepto is not True:
                raise ExtensionError("Antes de activarla tienes que leer y aceptar su aviso.")
            aceptada = date.today().isoformat()
        estado[id_] = {"activa": bool(activa), "sha256": p.sha256, "aceptada": aceptada}
        self._guardar_estado(estado)
        return self.ficha(p)

    def quitar(self, id_: str, borrar_respuestas: bool = False) -> None:
        self._ruta(id_).unlink(missing_ok=True)
        estado = self._estado()
        estado.pop(id_, None)
        self._guardar_estado(estado)
        self._paquetes = None
        if borrar_respuestas:
            self._ruta_respuestas(id_).unlink(missing_ok=True)

    # --- respuestas ---
    def respuestas(self, p: Paquete) -> dict[str, Any]:
        """Respuestas guardadas que siguen siendo válidas para este paquete."""
        try:
            meta, _ = frontmatter.parse(self._ruta_respuestas(p.id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        salida = {}
        for clave, pregunta in p.preguntas.items():
            if (valor := meta.get(f"r_{clave}")) is not None:
                try:
                    salida[clave] = pregunta.validar(valor)
                except ExtensionError:
                    continue  # la actualización cambió la pregunta
        return salida

    def responder(self, id_: str, valores: dict[str, Any]) -> dict[str, Any]:
        """Guarda respuestas. ``None`` borra una."""
        p = self._existente(id_)
        respuestas = self.respuestas(p)
        for clave, valor in valores.items():
            if clave not in p.preguntas:
                raise ExtensionError("Esa pregunta no existe.")
            if valor is None:
                respuestas.pop(clave, None)
            else:
                respuestas[clave] = p.preguntas[clave].validar(valor)
        lineas = [f"# {p.manifiesto.nombre}", "", "Tus respuestas a esta extensión.", ""]
        for clave, valor in respuestas.items():
            legible = {True: "Sí", False: "No"}[valor] if isinstance(valor, bool) else (
                f"{valor:g}" if isinstance(valor, float) else valor
            )
            unidad = p.preguntas[clave].unidad or ""
            lineas.append(f"- {p.textos.mensajes[p.preguntas[clave].texto]} **{f'{legible} {unidad}'.strip()}**")
        texto = frontmatter.dump(
            {"tipo": "extension", "extension": id_, **{f"r_{k}": v for k, v in respuestas.items()}},
            "\n".join(lineas) + "\n",
        )
        atomic_write_text(self._ruta_respuestas(id_), texto)
        return self.ficha(p)

    # --- salud ---
    def de_salud(self) -> list[Paquete]:
        """Extensiones activas que tratan una condición de salud."""
        return [p for id_, p in self._instaladas().items() if p.manifiesto.salud and self.activa(id_)]

    # --- motor ---
    def motor(self, perfil: Optional[Perfil]) -> Optional[MotorReglas]:
        """Reglas de las extensiones activas, o ``None`` si no hay ninguna."""
        estado = self._estado()
        activas = [
            p for id_, p in self._instaladas().items() if estado.get(id_, {}).get("activa") is True
        ]
        if not activas:
            return None
        return MotorReglas(activas, perfil, {p.id: self.respuestas(p) for p in activas})

    def danadas_activas(self) -> list[str]:
        """Extensiones que estaban activas y ya no se pueden aplicar."""
        self._instaladas()
        estado = self._estado()
        return [i for i in self._danadas if estado.get(i, {}).get("activa") is True]
