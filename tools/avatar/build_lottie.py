"""Genera las animaciones Lottie del avatar de NutritionAgent.

El robot es una versión vectorial del avatar de la marca
(avatar-nutrition-agent.png): casco con visor negro, auriculares, cuerpo
blanco, pulgar arriba. Los ojos son verde neón como el icono; en el estado
«investigando» se vuelven cian, el color original del avatar.

Uso, desde la raíz del proyecto:

    python tools/avatar/build_lottie.py

Escribe un .json por estado en desktop/src/avatar/. No necesita
dependencias: solo construye diccionarios y los guarda.
"""

from __future__ import annotations

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SALIDA = RAIZ / "desktop" / "src" / "avatar"

FPS = 30
W = H = 512


def rgb(hexa: str, alpha: float = 1.0) -> list[float]:
    hexa = hexa.lstrip("#")
    return [round(int(hexa[i : i + 2], 16) / 255, 4) for i in (0, 2, 4)] + [alpha]


BLANCO = rgb("#F4F8F6")
SOMBRA = rgb("#D9E3EE")  # sombreado azulado del avatar original
CONTORNO = rgb("#08111A")
VISOR = rgb("#050B12")
NEON = rgb("#6FF29A")
CIAN = rgb("#4FD8E3")
AMBAR = rgb("#F5B74A")
BRILLO = rgb("#FFFFFF", 0.14)

TRAZO = 11  # contorno a escala 512


# --- Propiedades -----------------------------------------------------------


def fijo(valor):
    return {"a": 0, "k": valor}


def _lista(v):
    return v if isinstance(v, list) else [v]


SUAVE = ({"x": [0.42], "y": [0]}, {"x": [0.58], "y": [1]})  # ease in-out
SALIDA_SUAVE = ({"x": [0.16], "y": [0]}, {"x": [0.3], "y": [1]})


def anim(claves, curva=SUAVE):
    """claves: [(frame, valor), ...]. El último valor se mantiene."""
    k = []
    for n, (t, v) in enumerate(claves):
        kf = {"t": t, "s": _lista(v)}
        if n < len(claves) - 1:
            kf["o"], kf["i"] = curva
        k.append(kf)
    return {"a": 1, "k": k}


def transform(p=(0, 0), a=(0, 0), s=(100, 100), r=0, o=100):
    def prop(v, dims):
        if isinstance(v, dict):
            return v
        return fijo(list(v)[:dims] if dims > 1 else v)

    return {
        "ty": "tr",
        "p": prop(p, 2),
        "a": prop(a, 2),
        "s": prop(s, 2),
        "r": prop(r, 1),
        "o": prop(o, 1),
        "sk": fijo(0),
        "sa": fijo(0),
    }


def ks_capa(p=(256, 256), a=(256, 256), s=(100, 100), r=0, o=100):
    def prop(v, dims):
        if isinstance(v, dict):
            return v
        v = list(v) if dims > 1 else v
        return fijo(v + [0] if dims == 3 else v)

    return {"o": prop(o, 1), "r": prop(r, 1), "p": prop(p, 3), "a": prop(a, 3), "s": prop(s, 3)}


# --- Formas ----------------------------------------------------------------


def elipse(x, y, w, h):
    return {"ty": "el", "p": fijo([x, y]), "s": fijo([w, h]), "d": 1}


def rect(x, y, w, h, radio):
    return {"ty": "rc", "p": fijo([x, y]), "s": fijo([w, h]), "r": fijo(radio), "d": 1}


def trazo_forma(v, i=None, o=None, cerrado=False):
    ceros = [[0, 0]] * len(v)
    return {"c": cerrado, "v": v, "i": i or ceros, "o": o or ceros}


def ruta(forma):
    return {"ty": "sh", "ks": forma if "a" in forma else fijo(forma), "d": 1}


def relleno(color, opacidad=100):
    return {"ty": "fl", "c": fijo(color), "o": fijo(opacidad) if not isinstance(opacidad, dict) else opacidad, "r": 1}


def trazo(color, ancho=TRAZO, opacidad=100):
    return {
        "ty": "st",
        "c": fijo(color),
        "o": fijo(opacidad) if not isinstance(opacidad, dict) else opacidad,
        "w": fijo(ancho),
        "lc": 2,
        "lj": 2,
    }


def grupo(nombre, items, tr=None):
    return {"ty": "gr", "nm": nombre, "it": items + [tr or transform()]}


def pieza(nombre, forma, color=BLANCO):
    """Forma blanca con contorno oscuro, como el dibujo original."""
    return grupo(nombre, [forma, trazo(CONTORNO), relleno(color)])


def tubo(nombre, puntos, grosor=30):
    """Extremidad: trazo blanco sobre un trazo oscuro más ancho."""
    v = [list(p) for p in puntos]
    forma = trazo_forma(v)
    return grupo(
        nombre,
        [ruta(forma), trazo(BLANCO, grosor), trazo(CONTORNO, grosor + TRAZO * 2)],
    )


# --- Capas -----------------------------------------------------------------


class Escena:
    def __init__(self, nombre: str, frames: int):
        self.nombre = nombre
        self.frames = frames
        self.capas: list[dict] = []
        self._ind = 0

    def _base(self, nombre, ty, ks, padre):
        self._ind += 1
        capa = {
            "ddd": 0,
            "ind": self._ind,
            "ty": ty,
            "nm": nombre,
            "sr": 1,
            "ks": ks,
            "ao": 0,
            "ip": 0,
            "op": self.frames,
            "st": 0,
            "bm": 0,
        }
        if padre:
            capa["parent"] = padre
        return capa

    def nulo(self, nombre, ks, padre=None) -> int:
        self.capas.append(self._base(nombre, 3, ks, padre))
        return self._ind

    def formas(self, nombre, shapes, padre=None, ks=None) -> int:
        capa = self._base(nombre, 4, ks or ks_capa(), padre)
        capa["shapes"] = shapes
        self.capas.append(capa)
        return self._ind

    def json(self):
        # En Lottie la primera capa del array se dibuja encima: se invierte
        # para poder declarar de fondo a frente.
        return {
            "v": "5.7.4",
            "fr": FPS,
            "ip": 0,
            "op": self.frames,
            "w": W,
            "h": H,
            "nm": f"NutritionAgent · {self.nombre}",
            "ddd": 0,
            "assets": [],
            "layers": list(reversed(self.capas)),
        }


# --- Ojos ------------------------------------------------------------------

OJO_IZQ = (220, 158)
OJO_DER = (292, 158)


def ojo_arco(ancho=40, alto=30):
    """Arco feliz «^» centrado en (0, 0)."""
    m = ancho / 2
    return trazo_forma(
        [[-m, alto / 2], [m, alto / 2]],
        i=[[0, 0], [0, -alto * 1.25]],
        o=[[0, -alto * 1.25], [0, 0]],
    )


def ojo_plano(ancho=36):
    m = ancho / 2
    return trazo_forma([[-m, 4], [m, 4]])


def ojos(escena, padre, color, forma, escala=None, desplazamiento=None):
    grupos = []
    for nombre, (x, y) in (("ojo izq", OJO_IZQ), ("ojo der", OJO_DER)):
        tr = transform(p=(x, y), s=escala or (100, 100))
        if desplazamiento:
            tr["p"] = anim([(t, [x + dx, y + dy]) for t, (dx, dy) in desplazamiento])
        grupos.append(grupo(nombre, [ruta(forma), trazo(color, 13)], tr))
    return escena.formas("ojos", grupos, padre)


# --- Robot -----------------------------------------------------------------

HOMBRO_IZQ = (196, 292)
HOMBRO_DER = (316, 292)
CUELLO = (256, 262)


def robot(
    escena: Escena,
    *,
    flotar=None,
    cabeza_giro=None,
    brazo_izq_giro=None,
    brazo_der_giro=None,
    color_ojos=NEON,
    forma_ojos=None,
    escala_ojos=None,
    mirar=None,
    extras_visor=(),
    oreja_brillo=None,
):
    raiz = escena.nulo("raíz", ks_capa(p=flotar or (256, 256)))

    cabeza = escena.nulo(
        "cabeza",
        ks_capa(p=CUELLO, a=CUELLO, r=cabeza_giro or 0),
        padre=raiz,
    )

    # Piernas y zapatos (detrás del torso).
    # Dentro de un grupo, el primer elemento se dibuja encima.
    piernas = []
    for lado, x in (("izq", 214), ("der", 300)):
        piernas += [
            grupo(
                f"franja {lado}",
                [ruta(trazo_forma([[x - 26, 460], [x + 18, 460]])), trazo(NEON, 6)],
            ),
            pieza(f"zapato {lado}", rect(x, 464, 100, 58, 29)),
            grupo(f"suela {lado}", [rect(x, 486, 96, 22, 11), relleno(CONTORNO)]),
        ]
    for lado, x in (("izq", 226), ("der", 288)):
        piernas += [
            grupo(f"rodilla {lado}", [rect(x, 398, 44, 16, 8), relleno(CONTORNO)]),
            pieza(f"pierna {lado}", rect(x, 404, 50, 78, 24)),
        ]
    escena.formas("piernas", piernas, raiz)

    escena.formas(
        "cuello",
        [grupo("cuello", [rect(*CUELLO, 70, 30, 10), relleno(CONTORNO)])],
        raiz,
    )
    escena.formas(
        "torso",
        [
            grupo("sombra torso", [elipse(276, 334, 70, 60), relleno(SOMBRA, 55)]),
            pieza("torso", rect(256, 318, 150, 126, 60)),
            grupo("cintura", [elipse(256, 366, 104, 40), relleno(CONTORNO)]),
        ],
        raiz,
    )

    # Brazo derecho del robot (a la derecha del dibujo): mano con guante.
    tr_der = transform(p=HOMBRO_DER, a=HOMBRO_DER, r=brazo_der_giro or 0)
    escena.formas(
        "brazo der",
        [
            grupo(
                "brazo der",
                [
                    grupo("guante", [elipse(358, 378, 50, 48), trazo(CONTORNO), relleno(VISOR)]),
                    tubo("antebrazo", [HOMBRO_DER, (348, 326), (356, 366)]),
                ],
                tr_der,
            )
        ],
        raiz,
    )

    # Cabeza: auricular trasero, casco, auricular delantero, visor, ojos.
    escena.formas(
        "auricular izq",
        [pieza("auricular izq", elipse(132, 166, 44, 84))],
        cabeza,
    )
    escena.formas(
        "casco",
        [
            grupo("sombra casco", [rect(256, 218, 200, 44, 22), relleno(SOMBRA, 55)]),
            pieza("casco", rect(256, 150, 262, 210, 100)),
        ],
        cabeza,
    )
    anillo = trazo(CIAN if oreja_brillo else NEON, 8, oreja_brillo or 100)
    escena.formas(
        "auricular der",
        [
            grupo("luz", [elipse(388, 162, 20, 52), anillo]),
            pieza("auricular der", elipse(384, 162, 50, 92)),
        ],
        cabeza,
    )
    escena.formas(
        "visor",
        [
            grupo("brillo", [ruta(trazo_forma([[186, 112], [222, 100]])), trazo(BRILLO, 10)]),
            grupo("visor", [rect(256, 160, 200, 140, 62), trazo(CONTORNO, 6), relleno(VISOR)]),
        ],
        cabeza,
    )
    for extra in extras_visor:
        extra(escena, cabeza)
    ojos(
        escena,
        cabeza,
        color_ojos,
        forma_ojos or ojo_arco(),
        escala=escala_ojos,
        desplazamiento=mirar,
    )
    # Brazo izquierdo, delante del casco: pulgar arriba.
    tr_izq = transform(p=HOMBRO_IZQ, a=HOMBRO_IZQ, r=brazo_izq_giro or 0)
    escena.formas(
        "brazo izq",
        [
            grupo(
                "brazo izq",
                [
                    grupo(
                        "dedos",
                        [ruta(trazo_forma([[128, 248], [156, 248]])), trazo(CONTORNO, 5)],
                    ),
                    pieza("pulgar", rect(128, 206, 22, 44, 11)),
                    pieza("puño", rect(140, 246, 60, 54, 24)),
                    tubo("brazo", [HOMBRO_IZQ, (158, 318), (142, 272)]),
                ],
                tr_izq,
            )
        ],
        raiz,
    )

    return escena


# --- Movimientos reutilizables ---------------------------------------------


def flotacion(frames, amplitud=6, base=(256, 256)):
    x, y = base
    mitad = frames // 2
    return anim([(0, [x, y]), (mitad, [x, y - amplitud]), (frames, [x, y])])


def parpadeo(inicio):
    return anim(
        [
            (0, [100, 100]),
            (inicio, [100, 100]),
            (inicio + 3, [100, 12]),
            (inicio + 6, [100, 100]),
        ]
    )


def oscilar(frames, valores):
    paso = frames / (len(valores) - 1)
    return anim([(round(i * paso), v) for i, v in enumerate(valores)])


# --- Estados ---------------------------------------------------------------


def idle():
    n = 120
    e = Escena("idle", n)
    return robot(
        e,
        flotar=flotacion(n),
        cabeza_giro=oscilar(n, [0, -2, 0, 2, 0]),
        brazo_izq_giro=oscilar(n, [0, -4, 0]),
        escala_ojos=parpadeo(78),
    )


def saludo():
    n = 60
    e = Escena("saludo", n)
    return robot(
        e,
        flotar=flotacion(n, 5),
        cabeza_giro=oscilar(n, [0, 3, 0]),
        brazo_izq_giro=oscilar(n, [0, 16, -10, 16, -10, 0]),
    )


def _puntos(escena, padre, n):
    def capa(e, p):
        grupos = []
        for i, x in enumerate((236, 256, 276)):
            retraso = i * 6
            opac = anim(
                [(0, 25), (retraso, 25), (retraso + 8, 100), (retraso + 16, 25), (n, 25)]
            )
            grupos.append(grupo(f"punto {i}", [elipse(x, 202, 9, 9), relleno(NEON, opac)]))
        e.formas("puntos", grupos, p)

    return capa


def pensando():
    n = 48
    e = Escena("pensando", n)
    return robot(
        e,
        flotar=flotacion(n, 3),
        cabeza_giro=fijo(-6),
        brazo_izq_giro=fijo(18),
        forma_ojos=ojo_plano(28),
        mirar=[(0, (6, -6)), (n // 2, (12, -8)), (n, (6, -6))],
        extras_visor=(_puntos(e, None, n),),
    )


def _barrido(n):
    def capa(e, p):
        tr = transform(p=anim([(0, [-74, 0]), (n, [74, 0])]))
        opac = anim([(0, 0), (n // 4, 55), (3 * n // 4, 55), (n, 0)])
        e.formas(
            "barrido",
            [grupo("barrido", [rect(256, 160, 22, 118, 11), relleno(CIAN, opac)], tr)],
            p,
        )

    return capa


def investigando():
    n = 40
    e = Escena("investigando", n)
    return robot(
        e,
        flotar=flotacion(n, 3),
        cabeza_giro=fijo(3),
        color_ojos=CIAN,
        forma_ojos=ojo_arco(34, 22),
        extras_visor=(_barrido(n),),
        oreja_brillo=anim([(0, 30), (n // 2, 100), (n, 30)]),
    )


def _boca(n):
    def capa(e, p):
        escala = oscilar(n, [[100, 30], [100, 100], [100, 45], [100, 90], [100, 30]])
        forma = trazo_forma([[-14, 0], [14, 0]], i=[[0, 0], [0, 14]], o=[[0, 14], [0, 0]])
        e.formas(
            "boca",
            [grupo("boca", [ruta(forma), trazo(NEON, 8)], transform(p=(256, 196), s=escala))],
            p,
        )

    return capa


def hablando():
    n = 30
    e = Escena("hablando", n)
    return robot(
        e,
        flotar=flotacion(n, 3),
        cabeza_giro=oscilar(n, [0, -2, 0]),
        escala_ojos=oscilar(n, [[100, 100], [106, 92], [100, 100]]),
        extras_visor=(_boca(n),),
    )


def feliz():
    n = 42
    e = Escena("feliz", n)
    salto = anim(
        [(0, [256, 256]), (10, [256, 226]), (20, [256, 256]), (n, [256, 256])],
        SALIDA_SUAVE,
    )
    return robot(
        e,
        flotar=salto,
        cabeza_giro=oscilar(n, [0, -6, 4, 0]),
        brazo_izq_giro=anim([(0, 0), (10, -22), (24, 0), (n, 0)]),
        brazo_der_giro=anim([(0, 0), (10, -26), (24, 0), (n, 0)]),
        escala_ojos=oscilar(n, [[100, 100], [118, 118], [100, 100]]),
    )


def error():
    n = 36
    e = Escena("error", n)
    return robot(
        e,
        cabeza_giro=oscilar(n, [0, -7, 7, -5, 5, 0, 0]),
        brazo_izq_giro=fijo(40),
        color_ojos=AMBAR,
        forma_ojos=ojo_plano(30),
    )


ESTADOS = {
    "idle": idle,
    "saludo": saludo,
    "pensando": pensando,
    "investigando": investigando,
    "hablando": hablando,
    "feliz": feliz,
    "error": error,
}


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    for nombre, crear in ESTADOS.items():
        datos = crear().json()
        (SALIDA / f"{nombre}.json").write_text(
            json.dumps(datos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
    print("Animaciones en", SALIDA)


if __name__ == "__main__":
    main()
