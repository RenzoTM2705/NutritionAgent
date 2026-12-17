import { useEffect, useRef, useState } from "react";
import lottie from "lottie-web/build/player/lottie_light";
import { cx } from "../utils.js";
import idle from "../avatar/idle.json";
import saludo from "../avatar/saludo.json";
import pensando from "../avatar/pensando.json";
import investigando from "../avatar/investigando.json";
import hablando from "../avatar/hablando.json";
import feliz from "../avatar/feliz.json";
import error from "../avatar/error.json";

// Animaciones generadas por tools/avatar/build_lottie.py.
const ANIMACIONES = { idle, saludo, pensando, investigando, hablando, feliz, error };

// Estados que se reproducen una vez y vuelven a reposo.
const UNA_VEZ = { saludo: 2, feliz: 1, hablando: 3 };

const ETIQUETAS = {
  idle: "NutritionAgent",
  saludo: "NutritionAgent te saluda",
  pensando: "NutritionAgent está pensando",
  investigando: "NutritionAgent está buscando en internet",
  hablando: "NutritionAgent responde",
  feliz: "NutritionAgent celebra",
  error: "NutritionAgent encontró un problema",
};

const FALLBACK = `${import.meta.env.BASE_URL}brand/avatar.png`;

function prefiereQuieto() {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/**
 * Avatar animado del agente.
 *
 * `estado`: idle | saludo | pensando | investigando | hablando | feliz | error.
 * Los estados breves (saludo, feliz, hablando) se reproducen unas vueltas y
 * vuelven solos a «idle». Con movimiento reducido se muestra el primer frame.
 */
export default function Avatar({ estado = "idle", size = 48, className = "", decorativo = false }) {
  const contenedor = useRef(null);
  const [actual, setActual] = useState(estado);
  const [fallo, setFallo] = useState(false);

  useEffect(() => setActual(estado), [estado]);

  useEffect(() => {
    if (!contenedor.current || fallo) return undefined;
    const datos = ANIMACIONES[actual] || ANIMACIONES.idle;
    const quieto = prefiereQuieto();
    const vueltas = UNA_VEZ[actual];
    let anim;
    try {
      anim = lottie.loadAnimation({
        container: contenedor.current,
        renderer: "svg",
        loop: quieto ? false : vueltas ? vueltas - 1 : true,
        autoplay: !quieto,
        animationData: datos,
        rendererSettings: { preserveAspectRatio: "xMidYMid meet", progressiveLoad: true },
      });
    } catch {
      setFallo(true);
      return undefined;
    }
    if (quieto) anim.goToAndStop(0, true);
    const terminar = () => setActual("idle");
    if (vueltas && !quieto) anim.addEventListener("complete", terminar);
    return () => {
      anim.removeEventListener?.("complete", terminar);
      anim.destroy();
    };
  }, [actual, fallo]);

  const accesible = decorativo
    ? { "aria-hidden": true }
    : { role: "img", "aria-label": ETIQUETAS[actual] || ETIQUETAS.idle };

  if (fallo) {
    return (
      <img
        src={FALLBACK}
        alt={decorativo ? "" : ETIQUETAS.idle}
        width={size}
        height={size}
        className={cx("object-contain", className)}
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <div
      ref={contenedor}
      className={cx("shrink-0", className)}
      style={{ width: size, height: size }}
      {...accesible}
    />
  );
}
