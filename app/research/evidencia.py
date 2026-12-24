"""Fuentes recuperadas: tipo de estudio, puntuación explicable y duplicados.

La puntuación la decide Python con metadatos (tipo de publicación, año,
población), nunca el modelo, y cada punto queda escrito en ``motivos``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlparse

from app.core.texto import normalizar

# tipo -> (nombre visible, puntos, nivel)
TIPOS: dict[str, tuple[str, int, str]] = {
    "guia": ("guía clínica", 50, "alta"),
    "revision": ("revisión sistemática", 40, "alta"),
    "oficial": ("organismo oficial", 35, "alta"),
    "ensayo": ("ensayo clínico", 30, "moderada"),
    "observacional": ("estudio observacional", 20, "limitada"),
    "articulo": ("artículo científico", 12, "limitada"),
    "web": ("página web", 8, "limitada"),
}

_PUBLICACION = (
    ("guia", ("practice guideline", "guideline", "consensus development conference")),
    ("revision", ("systematic review", "meta-analysis", "network meta-analysis")),
    ("ensayo", ("randomized controlled trial", "clinical trial", "controlled clinical trial",
                "pragmatic clinical trial")),
    ("observacional", ("observational study", "cohort", "case-control", "comparative study")),
)
_EXCLUIDAS = (
    "retracted publication", "retraction of publication", "published erratum", "correction",
    "expression of concern", "retraction",
)
_TITULO_REVISION = re.compile(r"systematic review|meta-?analy", re.I)
# Las posturas de sociedades científicas suelen estar catalogadas como artículo.
_TITULO_GUIA = re.compile(
    r"position (?:stand|statement|paper)|(?:consensus|scientific) statement|clinical practice guideline", re.I
)
_TITULO_OBSERVACIONAL = re.compile(r"\bcohort\b|cross-sectional|case-control|observational", re.I)
_TITULO_PROTOCOLO = re.compile(r"\b(?:study |trial )?protocol\b", re.I)
_ANIMALES = re.compile(r"\b(?:mice|mouse|rats?|murine|rabbits?|zebrafish|in vitro|porcine|broilers?)\b", re.I)

_OFICIALES = (
    "who.int", "paho.org", "efsa.europa.eu", "nih.gov", "cdc.gov", "fda.gov", "usda.gov",
    "nhs.uk", "kdigo.org", "fao.org", "canada.ca",
)
_ACADEMICAS = (
    "cochrane.org", "cochranelibrary.com", "scielo", "bmj.com", "thelancet.com", "nature.com",
    "sciencedirect.com", "springer.com", "biomedcentral.com", "mdpi.com", "frontiersin.org",
    "wiley.com", "oup.com", "jamanetwork.com", "ahajournals.org", "elsevier.es",
)
# Contenido de usuarios sin revisión: no sirve como evidencia.
_SOCIALES = (
    "tiktok.com", "facebook.com", "instagram.com", "pinterest.", "youtube.com", "youtu.be",
    "x.com", "twitter.com", "reddit.com", "quora.com",
)
_RASTREO = re.compile(r"^(?:utm_\w+|fbclid|gclid|srsltid|ref)$", re.I)


@dataclass
class Evidencia:
    url: str
    titulo: str
    texto: str
    origen: str  # "Europe PMC", "PubMed" o "web"
    tipo: str = "web"
    anio: Optional[int] = None
    revista: Optional[str] = None
    doi: Optional[str] = None
    pmid: Optional[str] = None
    animales: bool = False
    # Fragmento más pertinente según el buscador (solo web).
    resumen: Optional[str] = None
    # La búsqueda trajo la página entera, no solo un fragmento.
    completa: bool = True
    puntos: float = 0.0
    motivos: list[str] = field(default_factory=list)

    @property
    def host(self) -> str:
        return (urlparse(self.url).hostname or "web").removeprefix("www.")

    @property
    def nivel(self) -> str:
        return "limitada" if self.animales else TIPOS[self.tipo][2]

    def ficha(self, n: int) -> dict[str, Any]:
        """Lo que la interfaz muestra de la fuente."""
        return {
            "n": n,
            "titulo": self.titulo or self.host,
            "url": self.url,
            "host": self.host,
            "tipo": self.tipo,
            "tipo_texto": TIPOS[self.tipo][0] + (" en animales o laboratorio" if self.animales else ""),
            "anio": self.anio,
            "revista": self.revista,
            "doi": self.doi,
            "pmid": self.pmid,
            "nivel": self.nivel,
            "motivos": list(self.motivos),
            "extracto": (self.resumen or self.texto)[:300],
        }

    def a_dict(self) -> dict[str, Any]:
        """Datos públicos para la caché (sin la puntuación, que depende de la pregunta)."""
        return {
            c: getattr(self, c)
            for c in ("url", "titulo", "texto", "origen", "tipo", "anio", "revista", "doi",
                      "pmid", "animales", "resumen", "completa")
        }


# --- clasificación ---
def excluida(tipos: Iterable[str], titulo: str) -> bool:
    """Retractados, avisos de retractación, fe de erratas y protocolos sin resultados."""
    bajos = {t.casefold() for t in tipos}
    return (
        any(t in bajos for t in _EXCLUIDAS)
        or titulo.casefold().lstrip("[ ").startswith(("retracted", "retraction", "withdrawn"))
        or "clinical trial protocol" in bajos
        or bool(_TITULO_PROTOCOLO.search(titulo) and not _TITULO_REVISION.search(titulo))
    )


def clasificar(tipos: Iterable[str], titulo: str) -> str:
    bajos = {t.casefold() for t in tipos}
    for tipo, nombres in _PUBLICACION:
        if any(n in bajos for n in nombres):
            return tipo
    if _TITULO_GUIA.search(titulo):
        return "guia"
    if _TITULO_REVISION.search(titulo):
        return "revision"
    if _TITULO_OBSERVACIONAL.search(titulo):
        return "observacional"
    return "articulo"


def es_animal(titulo: str, mesh: Iterable[str]) -> bool:
    terminos = {m.casefold() for m in mesh}
    if "humans" in terminos:
        return False
    return "animals" in terminos or bool(_ANIMALES.search(titulo))


def _en(host: str, sitios: tuple[str, ...]) -> bool:
    return any(host == s or host.endswith("." + s) or (s.endswith(".") and s in host) for s in sitios)


def desde_web(paginas: Iterable[dict[str, str]]) -> list[Evidencia]:
    """Páginas del buscador como evidencia, sin redes sociales."""
    salida = []
    for p in paginas:
        url = p.get("url") or ""
        if urlparse(url).scheme not in ("http", "https"):
            continue
        host = (urlparse(url).hostname or "").removeprefix("www.").lower()
        if _en(host, _SOCIALES):
            continue
        if host in ("pubmed.ncbi.nlm.nih.gov", "pmc.ncbi.nlm.nih.gov", "europepmc.org") or (
            host == "ncbi.nlm.nih.gov" or _en(host, _ACADEMICAS) or "scielo" in host
        ):
            tipo = clasificar((), p.get("titulo") or "")
        elif _en(host, _OFICIALES) or re.search(r"(?:^|\.)(?:gov|gob)(?:\.[a-z]{2})?$", host):
            tipo = "oficial"
        else:
            tipo = "web"
        salida.append(
            Evidencia(
                url=url,
                titulo=p.get("titulo") or "",
                texto=p.get("texto") or p.get("contenido") or "",
                origen="web",
                tipo=tipo,
                resumen=p.get("contenido"),
                completa=bool(p.get("texto")),
            )
        )
    return salida


# --- duplicados ---
def url_normalizada(url: str) -> str:
    p = urlparse(url)
    consulta = urlencode([(k, v) for k, v in parse_qsl(p.query) if not _RASTREO.match(k)])
    host = (p.hostname or "").lower().removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}{'?' + consulta if consulta else ''}"


_DOI = re.compile(r"10\.\d{4,9}/[^\s?#]+", re.I)
_PMID_URL = re.compile(r"(?:pubmed\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov/pubmed|europepmc\.org/article/med)/(\d+)", re.I)


def _claves(e: Evidencia) -> set[str]:
    claves = {"url:" + url_normalizada(e.url)}
    doi = e.doi or (m.group(0) if (m := _DOI.search(e.url)) else None)
    pmid = e.pmid or (m.group(1) if (m := _PMID_URL.search(e.url)) else None)
    if doi:
        claves.add("doi:" + doi.lower().rstrip("/."))
    if pmid:
        claves.add("pmid:" + pmid)
    titulo = normalizar(e.titulo)
    if len(titulo) > 40:
        claves.add("titulo:" + titulo)
    return claves


def sin_duplicados(fuentes: Iterable[Evidencia]) -> list[Evidencia]:
    """Un estudio por DOI, PMID, URL o título; se conserva el primero que llegó."""
    vistas: set[str] = set()
    salida = []
    for e in fuentes:
        claves = _claves(e)
        if claves & vistas:
            vistas |= claves
            continue
        vistas |= claves
        salida.append(e)
    return salida


# --- puntuación ---
# Raíces equivalentes: la fuente puede decir «renal» y la pregunta «kidney».
_EQUIVALENTES = (
    ("kidney", "renal", "nephro", "rinon", "glomerul"),
    ("salt", "sodium", "sal ", "sodio"),
    ("weight", "obes", "adipos", "peso"),
    ("heart", "cardi", "corazon"),
    ("blood pressure", "pressure", "hypertens", "presion", "hipertens"),
    ("sweetener", "edulcorante", "aspartame", "sucralose"),
    ("diabet", "glyc", "glucem"),
    ("coffee", "caffeine", "cafe"),
    ("strength", "resistance", "muscle", "hypertroph", "fuerza", "muscul"),
    ("fasting", "time restricted", "ayuno"),
)


# Fármacos y compuestos con «sodium» en el nombre que no hablan de comer sal.
_OTRO_SODIO = re.compile(r"\bsodium (?:glucose|bicarbonate|valproate|hyaluronate)\b")


def _raiz(termino: str) -> str:
    t = normalizar(termino)
    return t[:-1] if len(t) > 4 and t.endswith("s") else t


def contiene(termino: str, texto_normalizado: str) -> bool:
    raiz = _raiz(termino)
    if not raiz:
        return False
    grupo = next((g for g in _EQUIVALENTES if any(raiz.startswith(x.strip()) for x in g)), ())
    for x in (raiz, *grupo):
        # «sal » exige la palabra completa: si no, coincidiría con «salud».
        fin = r"\b" if x.endswith(" ") else ""
        if re.search(rf"\b{re.escape(x.strip())}{fin}", texto_normalizado):
            return True
    return False


def cobertura(terminos: list[str], texto: str) -> float:
    """Parte de los términos de la pregunta que trata el texto (0 a 1)."""
    if not terminos:
        return 1.0
    limpio = _OTRO_SODIO.sub(" ", normalizar(texto))
    return sum(contiene(t, limpio) for t in terminos) / len(terminos)


def puntuar(e: Evidencia, terminos: list[str], hoy: Optional[date] = None) -> Evidencia:
    """Rellena ``puntos`` y ``motivos``."""
    nombre, puntos, _ = TIPOS[e.tipo]
    e.motivos = [nombre]
    total = float(puntos)
    if e.anio:
        edad = (hoy or date.today()).year - e.anio
        if edad <= 5:
            total += 6
            e.motivos.append("reciente")
        elif edad > 15:
            total -= 6
            e.motivos.append("más de 15 años")
    if e.animales:
        total -= 25
        e.motivos.append("no se hizo en personas")
    en_titulo = cobertura(terminos, e.titulo)
    en_texto = cobertura(terminos, f"{e.titulo} {e.resumen or ''} {e.texto[:6000]}")
    total += 25 * en_titulo + 15 * en_texto
    if en_titulo >= 0.99:
        e.motivos.append("trata justo tu pregunta")
    elif en_texto < 0.5:
        total -= 30
        e.motivos.append("solo la toca de pasada")
    e.puntos = round(total, 1)
    return e
