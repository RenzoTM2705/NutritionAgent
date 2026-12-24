"""Texto de un documento del usuario (PDF, Word o texto plano).

El archivo se lee en memoria y no se guarda ni se ejecuta nada de él. El tipo
se decide por el contenido, no por el nombre.
"""

from __future__ import annotations

import base64
import binascii
import io
import logging
import re
import time
import zipfile
from xml.etree import ElementTree

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGINAS = 20
# Suficiente para una receta larga; más texto solo gasta cuota.
MAX_TEXTO = 24_000
_MAX_XML = 20 * 1024 * 1024
_SEGUNDOS_PDF = 20.0
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DATOS = re.compile(r"\Adata:[\w.+/-]*(?:;[\w=.+-]+)*;base64,")


class DocumentoNoValido(ValueError):
    """No se puede leer la receta; el mensaje es para el usuario."""


def limpiar(texto: str) -> str:
    """Una línea por renglón, sin espacios repetidos ni caracteres de control."""
    lineas = (
        " ".join(re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u200b\ufeff]", " ", linea).split())
        for linea in (texto or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    )
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()


def leer_archivo(url_datos: str) -> str:
    """Texto de un archivo en data URL. Lanza DocumentoNoValido."""
    # base64 ocupa 4/3: se corta antes de decodificar algo enorme.
    if not isinstance(url_datos, str) or len(url_datos) > MAX_BYTES * 4 // 3 + 300:
        raise DocumentoNoValido("El archivo supera los 10 MB.")
    cabecera = _DATOS.match(url_datos)
    if cabecera is None:
        raise DocumentoNoValido("No se pudo leer el archivo.")
    try:
        datos = base64.b64decode(url_datos[cabecera.end():], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DocumentoNoValido("El archivo está dañado.") from exc
    if len(datos) > MAX_BYTES:
        raise DocumentoNoValido("El archivo supera los 10 MB.")
    if datos[:1024].lstrip().startswith(b"%PDF-"):
        texto = _pdf(datos)
    elif datos.startswith(b"PK\x03\x04"):
        texto = _docx(datos)
    elif datos.startswith(b"\xd0\xcf\x11\xe0"):
        raise DocumentoNoValido("Es un Word antiguo (.doc). Guárdalo como .docx o pega el texto.")
    else:
        texto = _plano(datos)
    texto = limpiar(texto)
    if len(texto) < 20:
        raise DocumentoNoValido(
            "El archivo no tiene texto que se pueda leer. Si es un escaneo, usa la opción de foto."
        )
    return texto


def _pdf(datos: bytes) -> str:
    from pypdf import PdfReader  # solo al usarlo: no retrasa el arranque

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    limite = time.monotonic() + _SEGUNDOS_PDF
    try:
        lector = PdfReader(io.BytesIO(datos))
        if lector.is_encrypted and not lector.decrypt(""):
            raise DocumentoNoValido("El PDF tiene contraseña. Quítasela o pega el texto.")
        if len(lector.pages) > MAX_PAGINAS:
            raise DocumentoNoValido(
                f"El PDF tiene {len(lector.pages)} páginas y el máximo es {MAX_PAGINAS}. "
                "Sepáralo o pega solo la receta."
            )
        partes: list[str] = []
        for pagina in lector.pages:
            if time.monotonic() > limite:
                raise DocumentoNoValido("El PDF tarda demasiado en leerse. Pega el texto de la receta.")
            partes.append(pagina.extract_text() or "")
            if sum(map(len, partes)) > MAX_TEXTO * 2:
                break
        return "\n\n".join(partes)
    except DocumentoNoValido:
        raise
    except Exception as exc:  # pypdf lanza errores muy distintos con archivos rotos
        raise DocumentoNoValido("No se pudo leer el PDF. Pega el texto de la receta.") from exc


def _docx(datos: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > _MAX_XML:
                raise DocumentoNoValido("El documento de Word es demasiado grande.")
            with z.open(info) as f:
                xml = f.read(_MAX_XML + 1)
    except KeyError as exc:
        raise DocumentoNoValido("Usa un PDF, un Word (.docx) o un archivo de texto.") from exc
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise DocumentoNoValido("El documento de Word está dañado o protegido.") from exc
    # Un .docx nunca declara entidades: si las trae, no es de fiar.
    if len(xml) > _MAX_XML or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise DocumentoNoValido("El documento de Word no es válido.")
    try:
        raiz = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise DocumentoNoValido("El documento de Word está dañado.") from exc
    lineas: list[str] = []
    # Las celdas de tabla contienen párrafos: «Arroz | 200 g» va en una línea.
    en_tabla: set[int] = set()
    for fila in raiz.iter(f"{_W}tr"):
        celdas = []
        for celda in fila.iter(f"{_W}tc"):
            parrafos = list(celda.iter(f"{_W}p"))
            en_tabla.update(id(p) for p in parrafos[1:])
            celdas.append(" ".join(filter(None, (_parrafo(p) for p in parrafos))))
            en_tabla.update(id(p) for p in parrafos)
        primero = next(iter(fila.iter(f"{_W}p")), None)
        if primero is not None:
            primero.set("_fila", "  ".join(filter(None, celdas)))
    for p in raiz.iter(f"{_W}p"):
        if (fila_texto := p.get("_fila")) is not None:
            lineas.append(fila_texto)
        elif id(p) not in en_tabla:
            lineas.append(_parrafo(p))
    return "\n".join(lineas)


def _parrafo(p: ElementTree.Element) -> str:
    partes = []
    for nodo in p.iter():
        if nodo.tag == f"{_W}t":
            partes.append(nodo.text or "")
        elif nodo.tag in (f"{_W}tab", f"{_W}br", f"{_W}cr"):
            partes.append("\n" if nodo.tag != f"{_W}tab" else " ")
    return "".join(partes)


def _plano(datos: bytes) -> str:
    if b"\x00" in datos[:4096] and not datos.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise DocumentoNoValido("Usa un PDF, un Word (.docx) o un archivo de texto.")
    for codificacion in ("utf-16" if datos[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "cp1252"):
        try:
            return datos.decode(codificacion)
        except UnicodeDecodeError:
            continue
    raise DocumentoNoValido("No se pudo leer el archivo de texto.")
