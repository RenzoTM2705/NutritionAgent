"""Catálogo de proveedores compatibles con la API de OpenAI.

Permite que el usuario configure solo la API Key: el prefijo de la clave
identifica al proveedor, se consulta su lista de modelos y se elige uno
utilizable automáticamente. La URL y el modelo siguen siendo editables.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import OpenAICompatSettings
from app.providers.base import (
    ModeloIA,
    ProveedorError,
    ProveedorHTTPError,
)
from app.providers.openai_compat import OpenAICompatibleClient


@dataclass(frozen=True)
class ProveedorConocido:
    """Proveedor con URL base fija y prefijos de clave reconocibles."""

    id: str
    nombre: str
    base_url: str
    prefijos: tuple[str, ...] = ()
    modelos_preferidos: tuple[str, ...] = ()


# El orden importa poco: se elige el prefijo más largo que coincida.
CATALOGO: tuple[ProveedorConocido, ...] = (
    ProveedorConocido(
        "openrouter",
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        ("sk-or-",),
        (
            "nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            "nvidia/nemotron-3-nano-30b-a3b",
            "openai/gpt-4o-mini",
        ),
    ),
    ProveedorConocido(
        "nvidia",
        "NVIDIA NIM",
        "https://integrate.api.nvidia.com/v1",
        ("nvapi-",),
        ("nvidia/nemotron-3-nano-30b-a3b",),
    ),
    ProveedorConocido(
        "groq",
        "Groq",
        "https://api.groq.com/openai/v1",
        ("gsk_",),
        ("llama-3.3-70b-versatile",),
    ),
    ProveedorConocido(
        "xai",
        "xAI",
        "https://api.x.ai/v1",
        ("xai-",),
        ("grok-2-latest",),
    ),
    ProveedorConocido(
        "gemini",
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        ("AIza", "AQ."),
        (
            # Los alias «latest» siguen al modelo gratuito vigente; los
            # concretos se retiran (gemini-2.5-flash ya da 404 a claves nuevas).
            # Los «lite» responden en 1-3 s; gemini-flash-latest razona
            # mucho y tarda ~40 s por mensaje.
            "models/gemini-flash-lite-latest",
            "gemini-flash-lite-latest",
            "models/gemini-3.5-flash-lite",
            "models/gemini-3.1-flash-lite",
            "models/gemini-flash-latest",
            "gemini-flash-latest",
            "models/gemini-2.5-flash",
            "gemini-2.5-flash",
        ),
    ),
    ProveedorConocido(
        "together",
        "Together AI",
        "https://api.together.xyz/v1",
        ("together_",),
    ),
    ProveedorConocido(
        "openai",
        "OpenAI",
        "https://api.openai.com/v1",
        ("sk-proj-", "sk-svcacct-", "sk-"),
        ("gpt-4o-mini",),
    ),
)

_TERMINOS_NO_CONVERSACIONALES = (
    "embed",
    "whisper",
    "tts",
    "speech",
    "dall-e",
    "moderation",
    "rerank",
    "audio",
    "image",
    "ocr",
    "veo",
    "aqa",
    "-live",
    "computer-use",
    "robotics",
    "transcribe",
    "translate",
    "native-audio",
    "lyria",
    "nano-banana",
    "genie",
    "deep-research",
    "antigravity",
)


def proveedor_por_clave(api_key: str) -> ProveedorConocido | None:
    """Devuelve el proveedor cuyo prefijo coincide con la clave."""
    clave = (api_key or "").strip()
    if not clave:
        return None
    mejor: tuple[int, ProveedorConocido] | None = None
    for proveedor in CATALOGO:
        for prefijo in proveedor.prefijos:
            if clave.startswith(prefijo):
                if mejor is None or len(prefijo) > mejor[0]:
                    mejor = (len(prefijo), proveedor)
    return mejor[1] if mejor else None


def modelo_utilizable(modelo: str) -> bool:
    """Descarta modelos que no sirven para conversar."""
    bajo = modelo.lower()
    return not any(termino in bajo for termino in _TERMINOS_NO_CONVERSACIONALES)


def sugerir_modelo(
    modelos: list[str],
    *,
    actual: str = "",
    preferidos: tuple[str, ...] = (),
) -> str:
    """Elige un modelo razonable sin preguntar al usuario."""
    if not modelos:
        return actual
    if actual and actual in modelos:
        return actual
    for preferido in preferidos:
        if preferido in modelos:
            return preferido
    utiles = [m for m in modelos if modelo_utilizable(m)]
    if utiles:
        return utiles[0]
    return modelos[0]


def urls_candidatas(
    api_key: str, *, base_url_actual: str = ""
) -> list[tuple[ProveedorConocido | None, str]]:
    """URLs a probar, empezando por el proveedor que sugiere la clave."""
    candidatas: list[tuple[ProveedorConocido | None, str]] = []
    conocido = proveedor_por_clave(api_key)
    if conocido is not None:
        candidatas.append((conocido, conocido.base_url))
    actual = (base_url_actual or "").strip().rstrip("/")
    if actual and all(actual != url for _, url in candidatas):
        dueno = proveedor_por_url(actual)
        # La URL guardada de otro proveedor conocido no sirve para esta clave:
        # OpenRouter, por ejemplo, lista sus modelos sin pedir clave, y se
        # tomaría por buena una clave que luego rechaza.
        if dueno is None or dueno is conocido:
            candidatas.append((dueno, actual))
    return candidatas


def proveedor_por_url(base_url: str) -> ProveedorConocido | None:
    """El proveedor conocido cuya URL base es ``base_url``."""
    url = (base_url or "").strip().rstrip("/").lower()
    for proveedor in CATALOGO:
        if proveedor.base_url.lower() == url:
            return proveedor
    return None


def _resolver_modelo(
    disponibles: list[ModeloIA],
    modelos: list[str],
    *,
    actual: str,
    preferidos: tuple[str, ...],
) -> str:
    """Mantiene el modelo actual, aunque venga como nombre visible."""
    actual = (actual or "").strip()
    if actual:
        if actual in modelos:
            return actual
        bajo = actual.casefold()
        for modelo in disponibles:
            if modelo.nombre.casefold() == bajo or modelo.id.casefold() == bajo:
                return modelo.id
    return sugerir_modelo(modelos, preferidos=preferidos)


def detectar_proveedor(
    api_key: str,
    *,
    base_url_actual: str = "",
    modelo_actual: str = "",
    timeout_s: float = 15.0,
) -> dict:
    """Identifica el proveedor con la clave y lista sus modelos.

    ``modelo_actual`` puede ser un id o el nombre visible que muestra la
    interfaz (por ejemplo “Nemotron 3 Ultra”); si coincide, se conserva
    su id real. Lanza ``ProveedorError`` si ninguna URL responde.
    """
    clave = (api_key or "").strip()
    if not clave:
        raise ProveedorError(
            "Escribe la API Key del proveedor para detectar la conexión."
        )

    candidatas = urls_candidatas(clave, base_url_actual=base_url_actual)
    if not candidatas:
        raise ProveedorError(
            "No hay proveedor que probar. Escribe la API Key o la URL base."
        )

    errores: list[str] = []
    for conocido, url in candidatas:
        ajustes = OpenAICompatSettings(
            base_url=url,
            model="",
            requiere_api_key=True,
            timeout_s=timeout_s,
        )
        cliente = OpenAICompatibleClient(ajustes, api_key=clave)
        try:
            disponibles = cliente.list_models()
            modelos = [m.id for m in disponibles]
        except ProveedorHTTPError as exc:
            if exc.status_code == 404 and conocido is not None:
                # El proveedor acepta la clave pero no expone /models.
                return {
                    "proveedor": conocido.id,
                    "nombre": conocido.nombre,
                    "base_url": url,
                    "modelos": [],
                    "modelo": (
                        modelo_actual.strip()
                        or (
                            conocido.modelos_preferidos[0]
                            if conocido.modelos_preferidos
                            else ""
                        )
                    ),
                    "aviso": (
                        "El proveedor no expone la lista de modelos. "
                        "Escribe el modelo manualmente."
                    ),
                }
            errores.append(f"{url}: HTTP {exc.status_code}")
            continue
        except ProveedorError as exc:
            errores.append(f"{url}: {exc}")
            continue
        finally:
            cliente.close()

        # Solo modelos para conversar (fuera embeddings, imagen, vídeo, voz…).
        conversables = [m for m in disponibles if modelo_utilizable(m.id)]
        if conversables:
            disponibles = conversables
            modelos = [m.id for m in conversables]

        if modelos:
            elegido = _resolver_modelo(
                disponibles,
                modelos,
                actual=modelo_actual,
                preferidos=(
                    conocido.modelos_preferidos if conocido else ()
                ),
            )
            return {
                "proveedor": conocido.id if conocido else "personalizado",
                "nombre": conocido.nombre if conocido else "Proveedor propio",
                "base_url": url,
                "modelos": modelos,
                "modelo": elegido,
                "aviso": None,
            }
        errores.append(f"{url}: sin modelos disponibles")

    detalle = "; ".join(errores[:3]) if errores else "sin respuesta"
    raise ProveedorError(
        "No pude identificar el proveedor con esa clave. "
        f"Detalle: {detalle}. Revisa la clave o escribe la URL base."
    )
