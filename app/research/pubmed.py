"""PubMed (E-utilities de NCBI). Sin clave admite 3 peticiones por segundo.

NCBI sugiere enviar un correo de contacto; la app no lo envía nunca.
"""

from __future__ import annotations

import threading
import time
import xml.etree.ElementTree as ET
from typing import Optional

import requests

from app.research.evidencia import Evidencia, clasificar, es_animal, excluida
from app.research.literatura import pasos, pedir
from app.search.base import BusquedaError

_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
_SINTESIS = (
    "(systematic review[pt] OR meta-analysis[pt] OR practice guideline[pt] OR guideline[pt]"
    ' OR "position stand"[ti] OR "position statement"[ti])'
)
_PAUSA_S = 0.36
_turno = threading.Lock()
_ultima = 0.0


def _pedir(servicio: str, parametros: dict, timeout_s: float, session: Optional[requests.Session]):
    global _ultima
    with _turno:
        falta = _PAUSA_S - (time.monotonic() - _ultima)
        if falta > 0:
            time.sleep(falta)
        _ultima = time.monotonic()
    return pedir(
        _BASE + servicio,
        {"db": "pubmed", "tool": "NutritionAgent", **parametros},
        nombre="PubMed",
        timeout_s=timeout_s,
        session=session,
    )


def buscar(
    consulta: str,
    *,
    limite: int = 6,
    timeout_s: float = 12.0,
    session: Optional[requests.Session] = None,
) -> list[Evidencia]:
    ids: list[str] = []
    for terminos, sintesis in pasos(consulta):
        termino = " AND ".join([*terminos, "hasabstract", *([_SINTESIS] if sintesis else [])])
        resp = _pedir(
            "esearch.fcgi",
            {"term": termino, "retmode": "json", "retmax": limite, "sort": "relevance"},
            timeout_s,
            session,
        )
        try:
            nuevos = resp.json()["esearchresult"].get("idlist") or []
        except (ValueError, KeyError, AttributeError, TypeError) as exc:
            raise BusquedaError("PubMed devolvió una respuesta que no se entiende.") from exc
        ids += [str(i) for i in nuevos if str(i).isdigit() and str(i) not in ids]
        if len(ids) >= 3:
            break
    if not ids:
        return []
    resp = _pedir("efetch.fcgi", {"id": ",".join(ids[:limite]), "retmode": "xml"}, timeout_s, session)
    try:
        raiz = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        raise BusquedaError("PubMed devolvió una respuesta que no se entiende.") from exc
    leidos = [e for a in raiz.iter("PubmedArticle") if (e := _leer(a)) is not None]
    orden = {pmid: i for i, pmid in enumerate(ids)}
    return sorted(leidos, key=lambda e: orden.get(e.pmid or "", 99))


def _texto(nodo: Optional[ET.Element]) -> str:
    return " ".join("".join(nodo.itertext()).split()) if nodo is not None else ""


def _leer(articulo: ET.Element) -> Optional[Evidencia]:
    cita = articulo.find("MedlineCitation")
    art = cita.find("Article") if cita is not None else None
    if cita is None or art is None:
        return None
    pmid = _texto(cita.find("PMID"))
    titulo = _texto(art.find("ArticleTitle"))
    partes = []
    for p in art.findall("Abstract/AbstractText"):
        etiqueta = (p.get("Label") or "").capitalize()
        partes.append(f"{etiqueta}. {_texto(p)}" if etiqueta else _texto(p))
    resumen = " ".join(partes).strip()
    tipos = [_texto(t) for t in art.findall("PublicationTypeList/PublicationType")]
    if not pmid.isdigit() or not titulo or not resumen or excluida(tipos, titulo):
        return None
    doi = next(
        (_texto(i) for i in articulo.findall("PubmedData/ArticleIdList/ArticleId") if i.get("IdType") == "doi"),
        None,
    ) or next((_texto(i) for i in art.findall("ELocationID") if i.get("EIdType") == "doi"), None)
    fecha = _texto(art.find("Journal/JournalIssue/PubDate/Year")) or _texto(
        art.find("Journal/JournalIssue/PubDate/MedlineDate")
    )[:4]
    mesh = [_texto(m) for m in cita.findall("MeshHeadingList/MeshHeading/DescriptorName")]
    return Evidencia(
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        titulo=titulo.rstrip("."),
        texto=resumen,
        origen="PubMed",
        tipo=clasificar(tipos, titulo),
        anio=int(fecha) if fecha.isdigit() else None,
        revista=_texto(art.find("Journal/Title")) or None,
        doi=doi or None,
        pmid=pmid,
        animales=es_animal(titulo, mesh),
    )
