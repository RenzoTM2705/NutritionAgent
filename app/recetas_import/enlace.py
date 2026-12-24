"""Lee la receta de una página que indica el usuario.

Solo http y https, y solo direcciones públicas: la dirección se comprueba en la
conexión ya abierta, antes de enviar nada, de modo que ni un DNS que cambie ni
una redirección pueden llevar a un equipo de la red local.
"""

from __future__ import annotations

import ipaddress
import json
import re
import time
from html import unescape
from html.parser import HTMLParser
from typing import Any, Iterator, Optional
from urllib.parse import urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from app.recetas_import.extraer import DocumentoNoValido, limpiar
from app.search.base import USER_AGENT

MAX_HTML = 4 * 1024 * 1024
_REDIRECCIONES = 5
_SEGUNDOS = 25.0
_COPIAR = "Copia el texto de la receta y pégalo en la pestaña Texto."


class _DireccionPrivada(OSError):
    pass


def es_publica(ip: str) -> bool:
    try:
        direccion = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if isinstance(direccion, ipaddress.IPv6Address):
        # Una IPv4 privada también puede llegar escrita dentro de una IPv6.
        interna = direccion.ipv4_mapped or direccion.sixtofour
        if interna is not None:
            direccion = interna
        elif direccion in ipaddress.ip_network("64:ff9b::/96"):
            direccion = ipaddress.IPv4Address(int(direccion) & 0xFFFFFFFF)
    return direccion.is_global and not direccion.is_multicast


def _comprobar(sock: Any) -> Any:
    if not es_publica(sock.getpeername()[0]):
        sock.close()
        raise _DireccionPrivada("dirección no pública")
    return sock


class _Http(HTTPConnection):
    def _new_conn(self) -> Any:
        return _comprobar(super()._new_conn())


class _Https(HTTPSConnection):
    def _new_conn(self) -> Any:
        return _comprobar(super()._new_conn())


class _PoolHttp(HTTPConnectionPool):
    ConnectionCls = _Http


class _PoolHttps(HTTPSConnectionPool):
    ConnectionCls = _Https


class _SoloPublicas(HTTPAdapter):
    def init_poolmanager(self, *args: Any, **kw: Any) -> None:
        super().init_poolmanager(*args, **kw)
        self.poolmanager.pool_classes_by_scheme = {"http": _PoolHttp, "https": _PoolHttps}


def _sesion() -> requests.Session:
    s = requests.Session()
    # Sin proxys ni credenciales del entorno: la comprobación necesita ver el destino.
    s.trust_env = False
    s.mount("http://", _SoloPublicas())
    s.mount("https://", _SoloPublicas())
    return s


def validar_url(url: str) -> str:
    texto = (url or "").strip()
    if texto and "://" not in texto and re.match(r"[\w-]+(\.[\w-]+)+(/|\Z|\?)", texto):
        texto = f"https://{texto}"
    try:
        partes = urlsplit(texto)
        puerto = partes.port
    except ValueError as exc:
        raise DocumentoNoValido("El enlace no es válido.") from exc
    if partes.scheme not in ("http", "https") or not partes.hostname or len(texto) > 2000:
        raise DocumentoNoValido("Escribe un enlace que empiece por http:// o https://.")
    try:
        ipaddress.ip_address(partes.hostname)
    except ValueError:
        pass
    else:
        if not es_publica(partes.hostname):
            raise DocumentoNoValido("Ese enlace apunta a un equipo de una red privada.")
    if partes.username or partes.password or puerto not in (None, 80, 443):
        raise DocumentoNoValido("Ese tipo de enlace no se admite.")
    return texto


def descargar(url: str, sesion: Optional[requests.Session] = None) -> tuple[str, str]:
    """(HTML, dirección final). Lanza DocumentoNoValido."""
    sesion = sesion or _sesion()
    actual = validar_url(url)
    limite = time.monotonic() + _SEGUNDOS
    try:
        for _ in range(_REDIRECCIONES + 1):
            with sesion.get(
                actual,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
                timeout=(8, 12),
                stream=True,
                allow_redirects=False,
            ) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                    actual = validar_url(urljoin(actual, r.headers["Location"]))
                    continue
                if r.status_code in (401, 402, 403, 429, 451):
                    raise DocumentoNoValido(f"La página no permite que la app la lea. {_COPIAR}")
                if r.status_code != 200:
                    raise DocumentoNoValido(f"La página no está disponible (error {r.status_code}).")
                tipo = r.headers.get("Content-Type", "text/html").split(";")[0].strip().lower()
                if tipo not in ("text/html", "application/xhtml+xml", "text/plain"):
                    raise DocumentoNoValido(
                        "El enlace no es una página web. Si es un PDF, descárgalo y súbelo como archivo."
                    )
                cuerpo = bytearray()
                for trozo in r.iter_content(65536):
                    cuerpo += trozo
                    if len(cuerpo) > MAX_HTML or time.monotonic() > limite:
                        raise DocumentoNoValido(f"La página es demasiado grande o lenta. {_COPIAR}")
                return _decodificar(bytes(cuerpo), r.headers.get("Content-Type", "")), actual
    except requests.RequestException as exc:
        if "dirección no pública" in str(exc):
            raise DocumentoNoValido("Ese enlace apunta a un equipo de una red privada.") from exc
        raise DocumentoNoValido("No se pudo abrir la página. Revisa el enlace y tu conexión.") from exc
    raise DocumentoNoValido("La página redirige demasiadas veces.")


def _decodificar(cuerpo: bytes, tipo: str) -> str:
    m = re.search(r"charset=[\"']?([\w-]+)", tipo) or re.search(
        r"<meta[^>]+charset=[\"']?([\w-]+)", cuerpo[:4096].decode("ascii", "ignore"), re.I
    )
    try:
        return cuerpo.decode(m[1] if m else "utf-8", "replace")
    except LookupError:
        return cuerpo.decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# HTML -> texto
# ---------------------------------------------------------------------------
_IGNORAR = {
    "script", "style", "noscript", "template", "svg", "nav", "header", "footer",
    "aside", "form", "iframe", "button", "select", "head",
}
_BLOQUE = {
    "p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section",
    "article", "ul", "ol", "table", "dt", "dd", "main",
}
_VACIOS = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "embed", "wbr"}


class _Lector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_ld: list[str] = []
        self.titulo = ""
        self.todo: list[str] = []
        self.principal: list[str] = []
        self._ignorados: list[str] = []
        self._main = 0
        self._en_json = self._en_titulo = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "script" and (dict(attrs).get("type") or "").strip().lower() == "application/ld+json":
            self._en_json = True
            self.json_ld.append("")
            return
        if tag == "title":
            self._en_titulo = True
        if tag in _IGNORAR:
            self._ignorados.append(tag)
        if tag in ("main", "article"):
            self._main += 1
        if tag in _BLOQUE:
            self._escribir("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._en_json:
            self._en_json = False
            return
        if tag == "title":
            self._en_titulo = False
        if tag in self._ignorados:
            # Cierra también lo que la página dejó abierto dentro.
            while self._ignorados.pop() != tag:
                pass
        if tag in ("main", "article") and self._main:
            self._main -= 1
        if tag in _BLOQUE and tag not in _VACIOS:
            self._escribir("\n")

    def handle_data(self, data: str) -> None:
        if self._en_json:
            self.json_ld[-1] += data
        elif self._en_titulo:
            self.titulo += data
        else:
            self._escribir(data)

    def _escribir(self, texto: str) -> None:
        if self._ignorados:
            return
        self.todo.append(texto)
        if self._main:
            self.principal.append(texto)


def _recetas(nodo: Any, nivel: int = 0) -> Iterator[dict[str, Any]]:
    """Objetos schema.org/Recipe, también dentro de @graph o de listas."""
    if nivel > 6:
        return
    if isinstance(nodo, list):
        for n in nodo:
            yield from _recetas(n, nivel + 1)
    elif isinstance(nodo, dict):
        tipos = nodo.get("@type")
        tipos = tipos if isinstance(tipos, list) else [tipos]
        if any(isinstance(t, str) and t.rsplit("/", 1)[-1] == "Recipe" for t in tipos):
            yield nodo
            return
        for clave in ("@graph", "mainEntity", "mainEntityOfPage", "itemListElement", "item"):
            yield from _recetas(nodo.get(clave), nivel + 1)


def _textos(valor: Any, nivel: int = 0) -> list[str]:
    if nivel > 5 or valor is None:
        return []
    if isinstance(valor, (str, int, float)) and not isinstance(valor, bool):
        plano = re.sub(r"<[^>]{0,500}>", " ", unescape(str(valor)))
        return [t for t in limpiar(plano).split("\n") if t]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v, nivel + 1)]
    if isinstance(valor, dict):  # HowToStep y HowToSection
        return _textos(valor.get("itemListElement") or valor.get("text") or valor.get("name"), nivel + 1)
    return []


def _desde_schema(receta: dict[str, Any]) -> Optional[str]:
    ingredientes = _textos(receta.get("recipeIngredient") or receta.get("ingredients"))
    if len(ingredientes) < 2:
        return None
    # «4» y «4 porciones» suelen venir juntos: basta el más explicado.
    porciones = max(_textos(receta.get("recipeYield")), key=len, default="")
    pasos = _textos(receta.get("recipeInstructions"))
    return "\n".join(
        [
            *_textos(receta.get("name"))[:1],
            f"Porciones: {porciones}" if porciones else "",
            "Ingredientes:",
            *(f"- {i}" for i in ingredientes),
            "Preparación:",
            *(f"{n}. {p}" for n, p in enumerate(pasos, 1)),
        ]
    )


def texto_de_html(html: str) -> str:
    """La receta marcada para buscadores si existe; si no, el texto principal."""
    lector = _Lector()
    lector.feed(html)
    lector.close()
    for bloque in lector.json_ld:
        try:
            datos = json.loads(bloque, strict=False)
        except (ValueError, RecursionError):
            continue
        for receta in _recetas(datos):
            if texto := _desde_schema(receta):
                return texto
    principal, todo = limpiar("".join(lector.principal)), limpiar("".join(lector.todo))
    texto = principal if len(principal) > 300 else todo
    if len(texto) < 80:
        raise DocumentoNoValido(f"La página no muestra texto que se pueda leer. {_COPIAR}")
    return limpiar(f"{lector.titulo}\n{texto}")


def leer_enlace(url: str) -> tuple[str, str]:
    """(texto de la receta, dirección final)."""
    html, final = descargar(url)
    return texto_de_html(html), final
