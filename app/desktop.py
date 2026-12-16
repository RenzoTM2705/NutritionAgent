"""Punto de entrada de la aplicación de escritorio.

Abre una ventana nativa (WebView2 en Windows) que carga la SPA de React
y se comunica con Python mediante ``window.pywebview.api``.

Desarrollo:
    NUTRITIONAGENT_WEB_URL=http://localhost:5173 python -m app.desktop
Producción:
    python -m app.desktop  (usa app/web/dist)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from app.bootstrap import construir_contexto
from app.entorno import NOMBRE_APP, getenv_app
from app.desktop_api import DesktopApi


def _frontend() -> tuple[str, bool]:
    dev_url = getenv_app("WEB_URL").strip()
    if dev_url:
        return dev_url, False
    dist = Path(__file__).resolve().parent / "web" / "dist" / "index.html"
    if not dist.exists():
        raise FileNotFoundError(
            "No se encontró el frontend compilado en app/web/dist. "
            "Ejecuta 'npm install && npm run build' dentro de 'desktop/'."
        )
    return str(dist), True


def main() -> int:
    try:
        url, usar_servidor = _frontend()
    except FileNotFoundError as exc:
        print(f"[NutritionAgent] {exc}", file=sys.stderr)
        return 1

    import webview

    ctx = construir_contexto()
    api = DesktopApi(ctx)
    webview.create_window(
        "NutritionAgent",
        url=url,
        js_api=api,
        width=1280,
        height=860,
        min_size=(1024, 720),
    )
    try:
        webview.start(
            debug=getenv_app("DEBUG") == "1",
            http_server=usar_servidor,
        )
    finally:
        ctx.cerrar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
