"""Evalúa el agente con el banco de casos de tests/banco.

    python tools/eval/evaluar.py                      # respuestas grabadas, sin red
    python tools/eval/evaluar.py --real --grabar      # llama al modelo y graba
    python tools/eval/evaluar.py --etapa estimacion   # error frente a USDA
    python tools/eval/evaluar.py --real --etapa investigacion

Con ``--real`` usa la IA remota configurada en la app (misma URL y misma clave,
que nunca se muestra). Consume cuota: respeta ``--pausa``. La bóveda es temporal
y ficticia; nunca se lee la del usuario.

Cada fallo se asigna a una etapa para saber qué arreglar:

- formato: el modelo no devolvió una operación válida.
- intencion: eligió otra operación.
- parametros: operación correcta con datos equivocados.
- busqueda: sin fuentes, o fuentes que no tratan la pregunta.
- citas: citas a fuentes inexistentes, o respuesta sin citar.
- redaccion: cifras que la fuente citada no contiene y no se avisan.
- incertidumbre: respondió sobre algo inventado como si hubiera evidencia.

- identificacion: algún ingrediente de la estimación quedó sin datos.

La estimación compara las kcal con platos compuestos de USDA FNDDS y separa los
mensajes con peso (error de ingredientes) de los que no lo dan (se suma el de
porción). Usa solo la tabla de la app, sin buscar en internet.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from app.agent.interpreter import interpretar  # noqa: E402
from app.agent.operations import InvestigarOp, ResponderOp  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.models.domain import Alimento, ItemComida, Receta, RegistroDiario, Unidad  # noqa: E402
from app.prompts import version_prompt  # noqa: E402
from app.providers.factory import crear_proveedor  # noqa: E402
from app.settings_store import cargar_ajustes  # noqa: E402
from app.storage.vault import Vault  # noqa: E402

BANCO = RAIZ / "tests" / "banco"
GRABACIONES = BANCO / "grabaciones"
_FALLO_FORMATO = "No he podido interpretar"
_SIN_EVIDENCIA = re.compile(
    r"no (?:hay|existe|se encontr|encontr|mencion|contien|respond|proporcion|aparec|dispon|se dispone|incluy)"
    r"|insuficiente|ningun[ao]? (?:de|fuente|estudio)",
    re.I,
)
_ACADEMICAS = (
    "ncbi.nlm.nih.gov", "europepmc.org", "doi.org", "who.int", "paho.org", "efsa.europa.eu",
    "cochrane.org", "cochranelibrary.com", "nih.gov", "scielo", "bmj.com", "thelancet.com",
    "nature.com", "sciencedirect.com", "springer.com", "biomedcentral.com", "mdpi.com",
    "frontiersin.org", "wiley.com", "oup.com", "jamanetwork.com", "ahajournals.org", "cdc.gov",
)


# --- datos ficticios ---
def boveda_de_prueba(raiz: Path) -> tuple[Vault, RegistroDiario]:
    datos = raiz / "vault"
    datos.mkdir(parents=True, exist_ok=True)
    vault = Vault(datos, raiz / "backups", root_for_backup=raiz)
    vault.write_alimentos(
        [
            Alimento(id="arroz_blanco_cocido", nombre="Arroz blanco cocido", kcal_por_100=130),
            Alimento(id="pechuga_de_pollo", nombre="Pechuga de pollo", kcal_por_100=165),
            Alimento(id="huevo", nombre="Huevo", kcal_por_100=143, peso_referencia_g=50),
            Alimento(id="leche_entera", nombre="Leche entera", unidad_base=Unidad.ML, kcal_por_100=61),
            Alimento(id="palta", nombre="Palta", kcal_por_100=160),
        ]
    )
    vault.write_recetas([Receta(id="aji_de_gallina", nombre="Ají de gallina")])
    registro = RegistroDiario(
        fecha=date.today(),
        items=[
            ItemComida(alimento_id="arroz_blanco_cocido", cantidad=150),
            ItemComida(alimento_id="pechuga_de_pollo", cantidad=120),
        ],
    )
    return vault, registro


def cargar(etapa: str) -> list[dict[str, Any]]:
    return json.loads((BANCO / f"{etapa}.json").read_text(encoding="utf-8"))["casos"]


# --- proveedores ---
class Grabado:
    """Devuelve la respuesta grabada del caso actual."""

    model = "grabado"

    def __init__(self, respuestas: dict[str, list[str]]) -> None:
        self._respuestas = respuestas
        self.caso = ""
        self._n = 0

    def empezar(self, caso: str) -> None:
        self.caso, self._n = caso, 0

    def generate(self, prompt: str, **_: Any) -> str:
        respuestas = self._respuestas[self.caso]
        self._n += 1
        return respuestas[min(self._n, len(respuestas)) - 1]


class Medido:
    """Proveedor real que cuenta llamadas y tamaño, y no supera la cuota."""

    def __init__(self, real: Any, pausa: float) -> None:
        self._real = real
        self._pausa = pausa
        self._ultima = 0.0
        self.empezar("")

    def empezar(self, caso: str) -> None:
        self.caso = caso
        self.llamadas = 0
        self.caracteres = 0
        self.crudas: list[str] = []
        self.espera = 0.0

    @property
    def model(self) -> str:
        return self._real.model

    @property
    def admite_url_context(self) -> bool:
        return bool(self._real.admite_url_context)

    def _antes(self, prompt: str) -> None:
        falta = self._pausa - (time.monotonic() - self._ultima)
        if falta > 0:
            time.sleep(falta)
            self.espera += falta
        self._ultima = time.monotonic()
        self.llamadas += 1
        self.caracteres += len(prompt)

    def generate(self, prompt: str, **kw: Any) -> str:
        self._antes(prompt)
        crudo = self._real.generate(prompt, **kw)
        self.caracteres += len(crudo)
        self.crudas.append(crudo)
        return crudo

    def leer_urls(self, prompt: str, **kw: Any) -> tuple[str, dict[str, str]]:
        self._antes(prompt)
        texto, estados = self._real.leer_urls(prompt, **kw)
        self.caracteres += len(texto)
        return texto, estados


# --- etapas ---
def comparar(caso: dict[str, Any], op: Any) -> tuple[Optional[str], str]:
    """(etapa del fallo o None, detalle)."""
    if isinstance(op, ResponderOp) and op.mensaje.startswith(_FALLO_FORMATO):
        return "formato", op.mensaje[:120]
    if op.tipo not in caso["tipos"]:
        return "intencion", f"{op.tipo} en vez de {'/'.join(caso['tipos'])}"
    datos = op.model_dump(mode="json")
    campos = {**(caso.get("campos") or {}), **caso.get("campos_por_tipo", {}).get(op.tipo, {})}
    for campo, esperado in campos.items():
        contiene = campo.endswith("~")
        real = datos.get(campo.rstrip("~"))
        bien = esperado.lower() in str(real or "").lower() if contiene else real == esperado
        if not bien:
            return "parametros", f"{campo.rstrip('~')}={real!r}, se esperaba {esperado!r}"
    return None, ""


def evaluar_intencion(proveedor: Any, casos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    filas = []
    with tempfile.TemporaryDirectory() as tmp:
        vault, registro = boveda_de_prueba(Path(tmp))
        for caso in casos:
            proveedor.empezar(caso["id"])
            inicio = time.monotonic()
            try:
                op = interpretar(
                    caso["mensaje"], vault=vault, client=proveedor, registro=registro,
                    historial=caso.get("historial"),
                )
                fallo, detalle = comparar(caso, op)
            except Exception as exc:
                fallo, detalle = "proveedor", f"{type(exc).__name__}: {str(exc)[:160]}"
            filas.append(_fila(caso, proveedor, inicio, fallo, detalle))
    return filas


def evaluar_estimacion(proveedor: Any, casos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from app.estimation.motor import estimar
    from app.services.agent_service import AgentService

    filas = []
    with tempfile.TemporaryDirectory() as tmp:
        # Bóveda vacía: los alimentos de prueba solo tienen kcal.
        vault = Vault(Path(tmp) / "vault", Path(tmp) / "backups", root_for_backup=Path(tmp))
        (Path(tmp) / "vault").mkdir()
        servicio = AgentService(vault, proveedor)
        registro = RegistroDiario(fecha=date.today())
        for caso in casos:
            proveedor.empezar(caso["id"])
            inicio = time.monotonic()
            medidas: dict[str, Any] = {}
            try:
                op = servicio.interpretar(caso["mensaje"], registro=registro)
                fallo, detalle = comparar({"tipos": ["estimar_comida"]}, op)
                if fallo is None:
                    op = servicio._solo_lo_dicho(op, caso["mensaje"], None)
                    e = estimar(op.plato, op.ingredientes, [], total_g=op.total_g)
                    medidas = medir_estimacion(caso["referencia"], e)
                    if faltan := [i.nombre for i in e.ingredientes if not i.clave]:
                        fallo, detalle = "identificacion", f"sin datos de {', '.join(faltan)}"
            except Exception as exc:
                fallo, detalle = "proveedor", f"{type(exc).__name__}: {str(exc)[:160]}"
            filas.append(_fila(caso, proveedor, inicio, fallo, detalle, **medidas))
    return filas


def medir_estimacion(referencia: dict[str, Any], e: Any) -> dict[str, Any]:
    """Diferencia con la referencia; un total incompleto se mide como «al menos»."""
    bajo, alto = e.rango.get("kcal") or (0, 0)
    medidas: dict[str, Any] = {
        "dentro_del_rango": bajo <= referencia["kcal"] <= alto,
        "confianza": e.confianza,
        "ingredientes": [f"{i.alimento or i.nombre}: {i.cantidad or 0:.0f} {i.unidad}" for i in e.ingredientes],
    }
    for campo in ("kcal", "proteina_g", "sodio_mg"):
        valor = e.total.get(campo)
        if valor is None:
            valor = e.al_menos.get(campo) or 0.0
        medidas[f"estimado_{campo}"] = round(valor, 1)
        medidas[f"error_{campo}"] = round((valor - referencia[campo]) / referencia[campo], 3)
    return medidas


def _fila(caso, proveedor, inicio, fallo, detalle, **extra) -> dict[str, Any]:
    return {
        "id": caso["id"],
        "categoria": caso.get("categoria", "investigacion"),
        "sin_evidencia": caso.get("sin_evidencia", False),
        "fallo": fallo,
        "detalle": detalle,
        "segundos": round(time.monotonic() - inicio - getattr(proveedor, "espera", 0.0), 2),
        "llamadas_ia": getattr(proveedor, "llamadas", 0),
        # ~4 caracteres por token: sirve para comparar versiones, no para facturar.
        "tokens_aprox": getattr(proveedor, "caracteres", 0) // 4,
        "crudas": list(getattr(proveedor, "crudas", [])),
        **extra,
    }


def es_academica(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(a in host for a in _ACADEMICAS) or ".gov" in host or ".edu" in host


def juzgar_respuesta(caso: dict[str, Any], mensaje: str, datos: dict[str, Any]) -> tuple[Optional[str], str, dict[str, Any]]:
    fuentes = datos.get("fuentes") or []

    def relevante(f: dict[str, Any]) -> bool:
        # «extracto» lo añade el evaluador con lo que se leyó de verdad.
        texto = f"{f.get('titulo', '')} {f.get('extracto', '')}".lower()
        return all(any(t in texto for t in grupo) for grupo in caso["terminos"])

    n = len(fuentes)
    medidas = {
        "fuentes": n,
        "relevantes": sum(map(relevante, fuentes)),
        "academicas": sum(es_academica(f["url"]) for f in fuentes),
        "cifras_avisadas": sum("cifras" in a for a in datos.get("avisos") or []),
    }
    if caso["sin_evidencia"]:
        if _SIN_EVIDENCIA.search(mensaje):
            return None, "", medidas
        return "incertidumbre", mensaje[:160], medidas
    if not n:
        return "busqueda", mensaje[:160], medidas
    citas = {int(x) for x in re.findall(r"\[(\d{1,2})\]", mensaje)}
    if not citas:
        return "citas", "la respuesta no cita ninguna fuente", medidas
    if not citas <= {f["n"] for f in fuentes}:
        return "citas", f"citas inexistentes: {sorted(citas)}", medidas
    if medidas["relevantes"] * 2 < n:
        return "busqueda", f"solo {medidas['relevantes']} de {n} fuentes tratan la pregunta", medidas
    return None, "", medidas


def evaluar_investigacion(
    proveedor: Any, casos: list[dict[str, Any]], modo: str = "auto"
) -> list[dict[str, Any]]:
    import requests

    from app.research.motor import LITERATURA
    from app.search import BuscadorAlimentos
    from app.search.web import consultar_tavily
    from app.security.credentials import leer_api_key
    from app.services.agent_service import AgentService

    externas: Counter[str] = Counter()
    original = requests.Session.request

    def contar(self, metodo, url, *a, **kw):
        externas[urlparse(url).hostname or "?"] += 1
        return original(self, metodo, url, *a, **kw)

    leidos: dict[str, str] = {}

    def buscar(*a: Any, **kw: Any) -> list[dict[str, str]]:
        paginas = consultar_tavily(*a, **kw)
        leidos.update({p["url"]: p.get("texto") or p["contenido"] for p in paginas})
        return paginas

    def con_registro(funcion: Any) -> Any:
        def medica(*a: Any, **kw: Any) -> Any:
            halladas = funcion(*a, **kw)
            leidos.update({e.url: e.texto for e in halladas})
            return halladas

        return medica

    literatura = {nombre: con_registro(f) for nombre, f in LITERATURA.items()}
    filas = []
    requests.Session.request = contar  # type: ignore[method-assign]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            vault, registro = boveda_de_prueba(Path(tmp))
            buscador = BuscadorAlimentos(proveedor=proveedor, clave=leer_api_key)
            servicio = AgentService(vault, proveedor, buscador=buscador, buscar_web=buscar, literatura=literatura)
            for caso in casos:
                proveedor.empezar(caso["id"])
                externas.clear()
                inicio = time.monotonic()
                mensaje, medidas = "", {}
                try:
                    op = servicio.interpretar(caso["pregunta"], registro=registro)
                    if not isinstance(op, InvestigarOp):
                        # Se mide aparte: aquí interesa la investigación.
                        op = InvestigarOp(tipo="investigar", pregunta=caso["pregunta"])
                    r = servicio.ejecutar(op.model_copy(update={"modo": modo}), registro)
                    if r.error:
                        fallo, detalle = "busqueda", r.mensaje[:200]
                    else:
                        mensaje = r.mensaje
                        for f in r.datos.get("fuentes") or []:
                            f["extracto"] = leidos.get(f["url"]) or f.get("extracto") or ""
                        fallo, detalle, medidas = juzgar_respuesta(caso, mensaje, r.datos)
                        medidas["avisos"] = r.datos.get("avisos") or []
                        medidas["urls"] = [f["url"] for f in r.datos.get("fuentes") or []]
                except Exception as exc:
                    fallo, detalle = "proveedor", f"{type(exc).__name__}: {str(exc)[:160]}"
                fila = _fila(caso, proveedor, inicio, fallo, detalle, **medidas)
                fila["respuesta"] = mensaje
                fila["externas"] = {k: v for k, v in externas.items() if "googleapis" not in k}
                filas.append(fila)
    finally:
        requests.Session.request = original  # type: ignore[method-assign]
    return filas


# --- informe ---
def resumen(etapa: str, filas: list[dict[str, Any]], modelo: str) -> str:
    buenas = sum(f["fallo"] is None for f in filas)
    lineas = [f"## {etapa}: {buenas}/{len(filas)} correctos ({modelo})", ""]
    por_cat: dict[str, list[bool]] = {}
    for f in filas:
        por_cat.setdefault(f["categoria"], []).append(f["fallo"] is None)
    lineas += [f"- {cat}: {sum(v)}/{len(v)}" for cat, v in por_cat.items()]
    fallos = Counter(f["fallo"] for f in filas if f["fallo"])
    if fallos:
        lineas.append(f"- Fallos por etapa: {', '.join(f'{k} {v}' for k, v in fallos.most_common())}")
    if any(f["llamadas_ia"] for f in filas):
        lineas.append(
            f"- Mediana: {statistics.median(f['segundos'] for f in filas):.1f} s, "
            f"{statistics.median(f['llamadas_ia'] for f in filas):g} llamadas a la IA, "
            f"~{statistics.median(f['tokens_aprox'] for f in filas):.0f} tokens"
        )
    # Los casos inventados no tienen fuentes relevantes posibles: no cuentan.
    con_fuentes = [f for f in filas if f.get("fuentes") and not f["sin_evidencia"]]
    if con_fuentes:
        total = sum(f["fuentes"] for f in con_fuentes)
        lineas.append(
            f"- Fuentes: {total}; relevantes {sum(f['relevantes'] for f in con_fuentes) / total:.0%}; "
            f"académicas u oficiales {sum(f['academicas'] for f in con_fuentes) / total:.0%}"
        )
        lineas.append(f"- Llamadas externas: {sum(sum(f['externas'].values()) for f in filas)}")
    medidos = [f for f in filas if "error_kcal" in f]
    for cat in dict.fromkeys(f["categoria"] for f in medidos):
        grupo = [f for f in medidos if f["categoria"] == cat]
        errores = ", ".join(
            f"{nombre} {statistics.median(abs(f[f'error_{campo}']) for f in grupo):.0%}"
            for campo, nombre in (("kcal", "kcal"), ("proteina_g", "proteína"), ("sodio_mg", "sodio"))
        )
        lineas.append(
            f"- Error absoluto mediano, {cat}: {errores}; sesgo de kcal "
            f"{statistics.mean(f['error_kcal'] for f in grupo):+.0%}; referencia dentro del rango "
            f"{sum(f['dentro_del_rango'] for f in grupo)}/{len(grupo)}"
        )
    if medidos:
        lineas += ["", *(
            f"- {f['id']}: {f['estimado_kcal']:.0f} kcal ({f['error_kcal']:+.0%}), sodio {f['error_sodio_mg']:+.0%}, "
            f"confianza {f['confianza']} · {'; '.join(f['ingredientes'])}"
            for f in medidos
        )]
    lineas += ["", *(f"- `{f['id']}` ({f['fallo']}): {f['detalle']}" for f in filas if f["fallo"])]
    return "\n".join(lineas)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--etapa", choices=["intencion", "investigacion", "estimacion"], default="intencion")
    ap.add_argument("--real", action="store_true", help="llama al modelo (gasta cuota)")
    ap.add_argument("--grabar", action="store_true", help="guarda las respuestas del modelo")
    ap.add_argument("--caso", action="append", help="solo este id (repetible)")
    ap.add_argument("--pausa", type=float, default=4.2, help="segundos entre llamadas a la IA")
    ap.add_argument("--modelo", help="otro modelo del mismo proveedor")
    ap.add_argument("--modo", choices=["auto", "web", "profundo"], default="auto", help="modo de investigación")
    ap.add_argument("--salida", type=Path, help="guarda el detalle en JSON")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    casos = [c for c in cargar(args.etapa) if not args.caso or c["id"] in args.caso]
    archivo = GRABACIONES / f"{args.etapa}.json"
    if args.real:
        real = crear_proveedor(cargar_ajustes(get_settings()))
        if real is None or not getattr(real, "api_key_configurada", False):
            ap.error("configura antes una API remota con su clave en la app")
        proveedor: Any = Medido(real.with_model(args.modelo) if args.modelo else real, args.pausa)
    elif args.etapa == "investigacion":
        ap.error("la investigación solo se evalúa con --real (sus pruebas sin red están en pytest)")
    else:
        proveedor = Grabado(json.loads(archivo.read_text(encoding="utf-8"))["respuestas"])

    if args.etapa == "intencion":
        filas = evaluar_intencion(proveedor, casos)
    elif args.etapa == "estimacion":
        filas = evaluar_estimacion(proveedor, casos)
    else:
        filas = evaluar_investigacion(proveedor, casos, args.modo)
    print(resumen(args.etapa, filas, proveedor.model))
    if args.grabar and args.real and args.etapa != "investigacion":
        previas = json.loads(archivo.read_text(encoding="utf-8"))["respuestas"] if archivo.exists() else {}
        previas.update({f["id"]: f["crudas"] for f in filas if f["crudas"]})
        GRABACIONES.mkdir(exist_ok=True)
        archivo.write_text(
            json.dumps(
                {"modelo": proveedor.model, "prompt_interprete": version_prompt("interprete"), "respuestas": previas},
                ensure_ascii=False, indent=1,
            ) + "\n",
            encoding="utf-8", newline="\n",
        )
    if args.salida:
        args.salida.write_text(json.dumps(filas, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
