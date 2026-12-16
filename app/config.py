"""Configuración central de NutritionAgent.

Reglas:
- No hardcodear rutas absolutas del desarrollador.
- La raíz del proyecto se detecta desde la ubicación de este archivo.
- La ruta de datos es configurable vía NUTRITIONAGENT_DATA_DIR.
- Toda la configuración técnica se tipa y valida con Pydantic.
"""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

from app.entorno import NOMBRE_APP, getenv_app, migrar_carpeta_antigua

# --- Detección portable de la raíz del proyecto o del bundle ---
# En desarrollo, este archivo vive en <raíz>/app/config.py (parents[1] = raíz).
# Congelado con PyInstaller, los recursos se extraen a sys._MEIPASS.
_IS_FROZEN: bool = bool(getattr(sys, "frozen", False))
if _IS_FROZEN:
    PROJECT_ROOT: Path = Path(sys._MEIPASS)  # type: ignore[attr-defined]
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _appdata_dir() -> Path:
    """Directorio de datos del usuario en Windows: %LOCALAPPDATA%\\NutritionAgent."""
    local = os.getenv("LOCALAPPDATA")
    if local:
        return Path(local) / NOMBRE_APP
    # Fallback razonable para otros SO (no soportado en esta fase)
    home = Path.home()
    return home / ".local" / "share" / NOMBRE_APP


def _resolve_env_file() -> Path:
    """Devuelve la ruta del .env activo.

    - Si estamos congelados: %LOCALAPPDATA%/NutritionAgent/.env.
      Si no existe, se crea a partir de PROJECT_ROOT/.env.example.
    - Si no: PROJECT_ROOT/.env.
    """
    if _IS_FROZEN:
        # Antes de leer el .env: trae los datos de la versión «NutricionAgent».
        migrar_carpeta_antigua(ejemplo_env=PROJECT_ROOT / ".env.example")
        target = _appdata_dir() / ".env"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            ejemplo = PROJECT_ROOT / ".env.example"
            if ejemplo.exists():
                target.write_text(
                    ejemplo.read_text(encoding="utf-8"), encoding="utf-8"
                )
        return target
    return PROJECT_ROOT / ".env"


_ENV_FILE = _resolve_env_file()
if _ENV_FILE.exists():
    load_dotenv(_ENV_FILE, override=False)


def _resolve_data_dir() -> Path:
    """Resuelve la ruta de datos del usuario.

    Prioridad:
    1. NUTRITIONAGENT_DATA_DIR (absoluta, o relativa a la raíz del proyecto).
    2. Modo congelado: %LOCALAPPDATA%/NutritionAgent/data/vault
    3. Modo desarrollo: PROJECT_ROOT/data/vault
    """
    raw = getenv_app("DATA_DIR").strip()
    if raw:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (PROJECT_ROOT / p).resolve()
        return p
    if _IS_FROZEN:
        return _appdata_dir() / "data" / "vault"
    return PROJECT_ROOT / "data" / "vault"


class OllamaSettings(BaseModel):
    host: str = "http://localhost:11434"
    model: str = "qwen3:4b-instruct-2507-q4_K_M"
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    num_ctx: int = Field(default=4096, ge=512, le=131072)
    keep_alive: str = "5m"
    timeout_s: float = Field(default=120.0, gt=0.0)

    @field_validator("host")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")


class OpenAICompatSettings(BaseModel):
    """Ajustes de cualquier API compatible con OpenAI."""

    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    # Suficiente para modelos de razonamiento; las respuestas son JSON cortos.
    max_tokens: int = Field(default=2048, ge=1, le=32768)
    timeout_s: float = Field(default=120.0, gt=0.0)
    # Los servidores locales (LM Studio, vLLM, Ollama /v1) suelen no pedir clave.
    requiere_api_key: bool = True

    @field_validator("base_url")
    @classmethod
    def _normalizar_base_url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v:
            raise ValueError("La URL del proveedor no puede estar vacía.")
        if not v.startswith(("http://", "https://")):
            raise ValueError("La URL debe empezar por http:// o https://.")
        sin_esquema = v.split("://", 1)[1]
        host = sin_esquema.split("/", 1)[0].lower()
        # Es fácil pegar la URL del panel en vez de la de la API.
        if host == "openrouter.ai" and "/api/" not in v:
            return "https://openrouter.ai/api/v1"
        if (
            host == "generativelanguage.googleapis.com"
            and "/openai" not in v
        ):
            return (
                "https://generativelanguage.googleapis.com/v1beta/openai"
            )
        # Si solo se indicó el host, se asume la ruta estándar /v1.
        if "/" not in sin_esquema:
            v = f"{v}/v1"
        return v


class AISettings(BaseModel):
    """Selección del proveedor de IA y sus ajustes."""

    proveedor: Literal["ollama", "openai_compatible", "ninguno"] = "ollama"
    ollama: OllamaSettings
    openai: OpenAICompatSettings


class Settings(BaseModel):
    project_root: Path
    data_dir: Path
    log_level: str = "INFO"
    ollama: OllamaSettings
    ai: AISettings

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        v = v.upper()
        if v not in allowed:
            raise ValueError(f"LOG_LEVEL inválido: {v}. Use uno de {sorted(allowed)}")
        return v

    def ensure_data_dir(self) -> Path:
        """Crea el directorio de datos si no existe y comprueba escritura."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        probe = self.data_dir / ".write_probe"
        try:
            probe.write_text("ok", encoding="utf-8")
        finally:
            try:
                probe.unlink()
            except FileNotFoundError:
                pass
        return self.data_dir


def _build_settings() -> Settings:
    ollama = OllamaSettings(
        host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        model=os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct-2507-q4_K_M"),
        temperature=float(os.getenv("OLLAMA_TEMPERATURE", "0.0")),
        num_ctx=int(os.getenv("OLLAMA_NUM_CTX", "4096")),
        keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", "5m"),
        timeout_s=float(os.getenv("OLLAMA_TIMEOUT_S", "120")),
    )
    openai_compat = OpenAICompatSettings(
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.0")),
        max_tokens=int(os.getenv("OPENAI_MAX_TOKENS", "2048")),
        timeout_s=float(os.getenv("OPENAI_TIMEOUT_S", "120")),
    )
    proveedor = getenv_app("PROVEEDOR", "ollama").strip().lower()
    if proveedor not in ("ollama", "openai_compatible", "ninguno"):
        proveedor = "ollama"
    return Settings(
        project_root=PROJECT_ROOT,
        data_dir=_resolve_data_dir(),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        ollama=ollama,
        ai=AISettings(
            proveedor=proveedor,  # type: ignore[arg-type]
            ollama=ollama,
            openai=openai_compat,
        ),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la configuración (cacheada)."""
    s = _build_settings()
    s.ensure_data_dir()
    return s