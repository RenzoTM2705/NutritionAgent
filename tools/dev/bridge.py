"""Puente HTTP de desarrollo: la API de escritorio sin ventana nativa.

Permite abrir la interfaz en un navegador normal (pnpm dev) con datos reales
de una bóveda de prueba, para revisar el diseño sin pywebview:

    python tools/dev/bridge.py [carpeta-de-datos]
    cd desktop && pnpm dev:bridge

Por defecto usa .dev-data/ en la raíz (ignorada por git), nunca la bóveda
del usuario. Solo escucha en 127.0.0.1.
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DATOS = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / ".dev-data"
os.environ["NUTRITIONAGENT_DATA_DIR"] = str(DATOS / "data" / "vault")
os.environ["NUTRITIONAGENT_SETTINGS_DIR"] = str(DATOS / "config")
sys.path.insert(0, str(RAIZ))

from app.bootstrap import construir_contexto  # noqa: E402
from app.desktop_api import DesktopApi  # noqa: E402

PUERTO = 8765
api = DesktopApi(construir_contexto())


class Manejador(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        metodo = self.path.rsplit("/", 1)[-1]
        largo = int(self.headers.get("Content-Length") or 0)
        args = json.loads(self.rfile.read(largo) or b"[]")
        funcion = getattr(api, metodo, None)
        if metodo.startswith("_") or not callable(funcion):
            respuesta = {"ok": False, "error": f"Método desconocido: {metodo}"}
        else:
            respuesta = funcion(*args)
        cuerpo = json.dumps(respuesta, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, formato, *args) -> None:
        sys.stderr.write("[bridge] " + formato % args + "\n")


if __name__ == "__main__":
    print(f"Puente de desarrollo en http://127.0.0.1:{PUERTO} (datos: {DATOS})")
    ThreadingHTTPServer(("127.0.0.1", PUERTO), Manejador).serve_forever()
