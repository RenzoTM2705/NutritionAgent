"""Genera los recursos de marca de NutritionAgent a partir de los originales.

Uso (desde la raíz del proyecto, con Pillow instalado):

    python tools/brand/build_assets.py "D:/Archivos/Fotos/Nutrition-Agent"

Escribe:
- desktop/public/brand/icono.png (512 px, fondo transparente) e icono-128.png
- desktop/public/brand/avatar.png (alto 720 px) y banner.png (ancho 1400 px)
- desktop/public/favicon.png (64 px)
- assets/nutritionagent.ico (16-256 px)

El icono original tiene fondo negro opaco: se vuelve transparente con un
relleno desde las esquinas, que se detiene en el contorno oscuro del robot.
"""

from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parents[2]
PUBLIC = RAIZ / "desktop" / "public"
BRAND = PUBLIC / "brand"


def _fondo_transparente(im: Image.Image, tolerancia: int = 14) -> Image.Image:
    """Quita el fondo negro conectado a los bordes (no el negro interior)."""
    im = im.convert("RGBA")
    w, h = im.size
    px = im.load()
    visto = bytearray(w * h)
    cola: deque[tuple[int, int]] = deque()
    for x in range(w):
        cola.extend(((x, 0), (x, h - 1)))
    for y in range(h):
        cola.extend(((0, y), (w - 1, y)))
    while cola:
        x, y = cola.popleft()
        i = y * w + x
        if visto[i]:
            continue
        visto[i] = 1
        r, g, b, _ = px[x, y]
        if max(r, g, b) > tolerancia:
            continue
        px[x, y] = (0, 0, 0, 0)
        if x > 0:
            cola.append((x - 1, y))
        if x < w - 1:
            cola.append((x + 1, y))
        if y > 0:
            cola.append((x, y - 1))
        if y < h - 1:
            cola.append((x, y + 1))
    return im


def _recortar_cuadrado(im: Image.Image, margen: float = 0.04) -> Image.Image:
    caja = im.getbbox()
    if caja:
        im = im.crop(caja)
    lado = int(max(im.size) * (1 + margen * 2))
    lienzo = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    lienzo.paste(im, ((lado - im.width) // 2, (lado - im.height) // 2), im)
    return lienzo


def _ajustar(im: Image.Image, *, ancho: int | None = None, alto: int | None = None) -> Image.Image:
    if ancho:
        alto = round(im.height * ancho / im.width)
    elif alto:
        ancho = round(im.width * alto / im.height)
    return im.resize((ancho, alto), Image.LANCZOS)


def main(origen: Path) -> None:
    BRAND.mkdir(parents=True, exist_ok=True)

    icono = _recortar_cuadrado(
        _fondo_transparente(Image.open(origen / "icono-nutrition-agent.png"))
    )
    icono.resize((512, 512), Image.LANCZOS).save(BRAND / "icono.png", optimize=True)
    icono.resize((128, 128), Image.LANCZOS).save(BRAND / "icono-128.png", optimize=True)
    icono.resize((64, 64), Image.LANCZOS).save(PUBLIC / "favicon.png", optimize=True)
    icono.resize((256, 256), Image.LANCZOS).save(
        RAIZ / "assets" / "nutritionagent.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    avatar = Image.open(origen / "avatar-nutrition-agent.png").convert("RGBA")
    avatar = avatar.crop(avatar.getbbox())
    _ajustar(avatar, alto=720).save(BRAND / "avatar.png", optimize=True)

    banner = Image.open(origen / "banner-nutrition-agent.png").convert("RGBA")
    _ajustar(banner, ancho=1400).save(BRAND / "banner.png", optimize=True)

    viejo = PUBLIC / "logo.png"
    if viejo.exists():
        viejo.unlink()
    print("Recursos generados en", BRAND)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
