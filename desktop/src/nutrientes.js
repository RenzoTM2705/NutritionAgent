import { num } from "./utils.js";

// Mismo catálogo que app/models/nutrientes.py. En un alimento, el campo lleva
// el sufijo _por_100. Un dato ausente es desconocido, nunca 0.
export const NUTRIENTES_EXTRA = [
  { campo: "sodio_mg", etiqueta: "Sodio", unidad: "mg", max: 60000 },
  { campo: "potasio_mg", etiqueta: "Potasio", unidad: "mg", max: 60000 },
  { campo: "fosforo_mg", etiqueta: "Fósforo", unidad: "mg", max: 60000 },
  { campo: "fibra_g", etiqueta: "Fibra", unidad: "g", max: 100 },
  { campo: "azucares_g", etiqueta: "Azúcares", unidad: "g", max: 100 },
  { campo: "grasa_saturada_g", etiqueta: "Grasa saturada", unidad: "g", max: 100 },
].map((n) => ({ ...n, por100: `${n.campo}_por_100` }));

export const conocido = (v) => v !== null && v !== undefined;

export const cantidadDe = (v, unidad) => `${num(v, unidad === "mg" ? 0 : 1)} ${unidad}`;

/** Copia los nutrientes adicionales de un candidato o alimento. */
export function extrasDe(origen) {
  return Object.fromEntries(
    NUTRIENTES_EXTRA.filter((n) => conocido(origen[n.por100])).map((n) => [n.por100, origen[n.por100]]),
  );
}

/** «900 mg» o «al menos 900 mg»; null si no se conoce nada. */
export function textoCobertura(c, unidad) {
  if (!c || !conocido(c.minimo)) return null;
  return `${c.faltan ? "al menos " : ""}${cantidadDe(c.minimo, unidad)}`;
}
