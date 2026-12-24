"""Europe PMC: literatura biomédica con resumen, tipo de estudio y DOI. Sin clave."""

from __future__ import annotations

import html
import re
from typing import Any, Optional

import requests

from app.research.evidencia import Evidencia, clasificar, es_animal, excluida
from app.research.literatura import pasos, pedir
from app.search.base import BusquedaError

URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
_SINTESIS = (
    '(PUB_TYPE:"systematic review" OR PUB_TYPE:"meta-analysis" OR PUB_TYPE:"practice guideline"'
    ' OR PUB_TYPE:"guideline" OR TITLE:"position stand" OR TITLE:"position statement")'
)


def limpiar(texto: Any) -> str:
    """Quita etiquetas y entidades: «<h4>Purpose</h4>To…» → «Purpose. To…»."""
    sin = re.sub(r"</h\d>", ". ", str(texto or ""))
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", sin)).split())


def _consulta(terminos: list[str], sintesis: bool) -> str:
    # Solo título y resumen: en el texto completo aparece cualquier palabra.
    partes = [f"TITLE_ABS:({' AND '.join(terminos)})", "HAS_ABSTRACT:y"]
    if sintesis:
        partes.append(_SINTESIS)
    return " AND ".join(partes)


def buscar(
    consulta: str,
    *,
    limite: int = 6,
    timeout_s: float = 12.0,
    session: Optional[requests.Session] = None,
) -> list[Evidencia]:
    encontrados: dict[str, Evidencia] = {}
    for terminos, sintesis in pasos(consulta):
        resp = pedir(
            URL,
            {
                "query": _consulta(terminos, sintesis),
                "format": "json",
                "resultType": "core",
                "pageSize": limite,
                "synonym": "true",
            },
            nombre="Europe PMC",
            timeout_s=timeout_s,
            session=session,
        )
        try:
            filas = resp.json()["resultList"]["result"]
        except (ValueError, KeyError, TypeError) as exc:
            raise BusquedaError("Europe PMC devolvió una respuesta que no se entiende.") from exc
        for fila in filas if isinstance(filas, list) else []:
            e = _leer(fila)
            if e is not None:
                encontrados.setdefault(e.url, e)
        if len(encontrados) >= 3:
            break
    return list(encontrados.values())[:limite]


def _leer(fila: Any) -> Optional[Evidencia]:
    if not isinstance(fila, dict):
        return None
    titulo, resumen = limpiar(fila.get("title")), limpiar(fila.get("abstractText"))
    tipos = (fila.get("pubTypeList") or {}).get("pubType") or []
    tipos = [tipos] if isinstance(tipos, str) else [str(t) for t in tipos]
    if not titulo or not resumen or excluida(tipos, titulo):
        return None
    pmid = str(fila.get("pmid") or "") or None
    doi = str(fila.get("doi") or "") or None
    if pmid:
        url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    elif doi:
        url = f"https://doi.org/{doi}"
    elif fila.get("source") and fila.get("id"):
        url = f"https://europepmc.org/article/{fila['source']}/{fila['id']}"
    else:
        return None
    mesh = [
        str(m.get("descriptorName") or "")
        for m in (fila.get("meshHeadingList") or {}).get("meshHeading") or []
        if isinstance(m, dict)
    ]
    anio = str(fila.get("pubYear") or "")
    return Evidencia(
        url=url,
        titulo=titulo.rstrip("."),
        texto=resumen,
        origen="Europe PMC",
        tipo=clasificar(tipos, titulo),
        anio=int(anio) if anio.isdigit() else None,
        revista=((fila.get("journalInfo") or {}).get("journal") or {}).get("title"),
        doi=doi,
        pmid=pmid,
        animales=es_animal(titulo, mesh),
    )
