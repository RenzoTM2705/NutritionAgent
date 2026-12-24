import { useEffect, useState } from "react";
import { call } from "../api.js";
import { cx } from "../utils.js";

const ESTADOS = {
  supera: { texto: "Supera el límite", punto: "bg-rose-500", tono: "text-rose-700 dark:text-rose-300" },
  por_debajo: { texto: "Por debajo del mínimo", punto: "bg-amber-500", tono: "text-amber-800 dark:text-amber-200" },
  cerca: { texto: "Cerca del límite", punto: "bg-amber-500", tono: "text-amber-800 dark:text-amber-200" },
  en_curso: { texto: "En curso", punto: "bg-slate-400", tono: "text-slate-600 dark:text-slate-300" },
  sin_datos: { texto: "Faltan datos", punto: "bg-slate-400", tono: "text-slate-600 dark:text-slate-300" },
  cumple: { texto: "Dentro del límite", punto: "bg-brand-500 dark:bg-brand-300", tono: "text-brand-800 dark:text-brand-300" },
  informa: { texto: "Solo informa", punto: "bg-slate-400", tono: "text-slate-600 dark:text-slate-300" },
};
// Lo que pide atención, arriba.
const ORDEN = Object.keys(ESTADOS);

const textoEstado = (r) => {
  if (r.tipo === "evitar") return "Conviene evitarlo";
  if (r.tipo === "avisar") return "Ten en cuenta";
  if (r.tipo === "minimo" && r.estado === "cerca") return "Cerca del mínimo";
  if (r.tipo === "minimo" && r.estado === "cumple") return "Mínimo alcanzado";
  return ESTADOS[r.estado].texto;
};

/** Límites de las extensiones activas, con su motivo y su fuente al desplegar. */
export default function Reglas({ reglas, titulo, className = "" }) {
  if (!reglas?.length) return null;
  const orden = [...reglas].sort((a, b) => ORDEN.indexOf(a.estado) - ORDEN.indexOf(b.estado));
  return (
    <section className={className} aria-label={titulo}>
      <h3 className="mb-1.5 text-[13px] font-semibold text-slate-600 dark:text-slate-300">{titulo}</h3>
      <ul className="divide-y divide-slate-200/80 dark:divide-slate-800">
        {orden.map((r) => (
          <li key={r.regla}>
            <details className="group">
              <summary className="flex cursor-pointer list-none items-start gap-2.5 rounded-lg py-2 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 [&::-webkit-details-marker]:hidden">
                <span className={cx("mt-1 h-2 w-2 shrink-0 rounded-full", ESTADOS[r.estado].punto)} aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <span className="font-semibold text-slate-800 dark:text-slate-100">{r.titulo}</span>
                    <span className={cx("font-medium", ESTADOS[r.estado].tono)}>{textoEstado(r)}</span>
                  </span>
                  <span className="tabular mt-0.5 block text-slate-500 dark:text-slate-400">{r.detalle}</span>
                </span>
              </summary>
              <div className="pb-2.5 pl-[18px] text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                <p>{r.texto}</p>
                <p className="mt-1 text-slate-500 dark:text-slate-400">
                  {r.extension} ·{" "}
                  <a href={r.url} target="_blank" rel="noreferrer" className="font-medium underline underline-offset-2">
                    {r.fuente}
                  </a>
                </p>
              </div>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Pide la evaluación cada vez que cambia ``clave``. Sin extensiones, lista vacía. */
export function useReglas(metodo, args, clave) {
  const [reglas, setReglas] = useState([]);
  useEffect(() => {
    let vigente = true;
    call(metodo, ...args)
      .then((r) => vigente && setReglas(r || []))
      .catch(() => vigente && setReglas([]));
    return () => {
      vigente = false;
    };
    // ``clave`` resume los argumentos.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [metodo, clave]);
  return reglas;
}
