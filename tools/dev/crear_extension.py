"""Empaqueta una carpeta con los cuatro JSON en un ``.nutriext`` ya comprobado.

    python tools/dev/crear_extension.py docs/ejemplos/mas-fibra-menos-sal [salida]

El mismo contenido da siempre el mismo SHA-256.
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.extensions.paquete import ARCHIVOS, EXTENSION, ExtensionError, leer_paquete  # noqa: E402


def empaquetar(carpeta: Path) -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre in ARCHIVOS:
            texto = (carpeta / nombre).read_text(encoding="utf-8")
            info = zipfile.ZipInfo(nombre, (1980, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, texto.encode("utf-8"))
    return salida.getvalue()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    contenido = empaquetar(Path(sys.argv[1]))
    try:
        p = leer_paquete(contenido)
    except ExtensionError as exc:
        print(f"No válido: {exc}")
        return 1
    destino = Path(sys.argv[2] if len(sys.argv) > 2 else ".") / f"{p.id}-{p.manifiesto.version}{EXTENSION}"
    destino.write_bytes(contenido)
    print(f"{destino}\nSHA-256 {p.sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
