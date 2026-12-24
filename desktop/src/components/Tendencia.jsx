import { useEffect, useRef, useState } from "react";
import { diaCorto } from "../utils.js";

const ALTO = 180;
const M = { arriba: 12, derecha: 56, abajo: 24, izquierda: 36 };
const dia = (iso) => Date.parse(`${iso}T12:00:00`) / 86_400_000;

/** Tres o cuatro marcas redondas que abarcan los datos. */
function escala(min, max) {
  const paso = [1, 2, 5, 10, 20, 50].find((p) => (max - min) / p <= 3) || 100;
  const abajo = Math.floor(min / paso) * paso;
  const arriba = Math.max(abajo + paso, Math.ceil(max / paso) * paso);
  return Array.from({ length: Math.round((arriba - abajo) / paso) + 1 }, (_, i) => abajo + i * paso);
}

/**
 * Línea en el tiempo de una medición. ``series``: [{ campo, nombre }], todas en
 * la misma unidad. Cada una se nombra al final de su línea.
 */
export default function Tendencia({ datos, series, unidad, titulo }) {
  const caja = useRef(null);
  const [ancho, setAncho] = useState(480);
  const [activo, setActivo] = useState(null);

  useEffect(() => {
    const ob = new ResizeObserver(([e]) => setAncho(Math.max(260, e.contentRect.width)));
    ob.observe(caja.current);
    return () => ob.disconnect();
  }, []);

  const valores = datos.flatMap((d) => series.map((s) => d[s.campo]));
  const marcas = escala(Math.min(...valores), Math.max(...valores));
  const [y0, y1] = [marcas[0], marcas.at(-1)];
  const [d0, d1] = [dia(datos[0].fecha), dia(datos.at(-1).fecha)];
  const hora = (d) => (d.hora ? (Number(d.hora.slice(0, 2)) - 12) / 24 : 0);
  const tramo = Math.max(1, d1 - d0 + 1);
  const x = (d) => M.izquierda + ((dia(d.fecha) + hora(d) - d0 + 0.5) / tramo) * (ancho - M.izquierda - M.derecha);
  const y = (v) => M.arriba + (1 - (v - y0) / (y1 - y0)) * (ALTO - M.arriba - M.abajo);

  const mover = (e) => {
    const px = e.clientX - caja.current.getBoundingClientRect().left;
    let mejor = 0;
    datos.forEach((d, i) => {
      if (Math.abs(x(d) - px) < Math.abs(x(datos[mejor]) - px)) mejor = i;
    });
    setActivo(mejor);
  };
  const punto = activo === null ? null : datos[activo];

  return (
    <div ref={caja} className="relative" onPointerMove={mover} onPointerLeave={() => setActivo(null)}>
      <svg width={ancho} height={ALTO} role="img" aria-label={`${titulo}: ${datos.length} mediciones, la última ${datos.at(-1).cifra}`}>
        {marcas.map((v) => (
          <g key={v}>
            <line x1={M.izquierda} x2={ancho - M.derecha} y1={y(v)} y2={y(v)} className="stroke-slate-200 dark:stroke-slate-800" />
            <text x={M.izquierda - 8} y={y(v) + 4} textAnchor="end" className="tabular fill-slate-500 text-[11px] dark:fill-slate-400">
              {v}
            </text>
          </g>
        ))}
        {punto ? (
          <line x1={x(punto)} x2={x(punto)} y1={M.arriba} y2={ALTO - M.abajo} className="stroke-slate-400 dark:stroke-slate-600" />
        ) : null}
        {series.map((s) => (
          <g key={s.campo}>
            <polyline
              fill="none"
              strokeWidth="2"
              strokeLinejoin="round"
              strokeLinecap="round"
              className="stroke-brand-600 dark:stroke-brand-300"
              points={datos.map((d) => `${x(d)},${y(d[s.campo])}`).join(" ")}
            />
            {datos.map((d, i) => (
              <circle
                key={d.id}
                cx={x(d)}
                cy={y(d[s.campo])}
                r={i === activo ? 5.5 : 4}
                strokeWidth="2"
                className="fill-brand-600 stroke-white dark:fill-brand-300 dark:stroke-slate-900"
              />
            ))}
            {s.nombre ? (
              <text x={x(datos.at(-1)) + 10} y={y(datos.at(-1)[s.campo]) + 4} className="fill-slate-600 text-[11px] font-semibold dark:fill-slate-300">
                {s.nombre}
              </text>
            ) : null}
          </g>
        ))}
        <text x={M.izquierda} y={ALTO - 6} className="fill-slate-500 text-[11px] dark:fill-slate-400">
          {diaCorto(datos[0].fecha)}
        </text>
        {d1 > d0 ? (
          <text x={ancho - M.derecha} y={ALTO - 6} textAnchor="end" className="fill-slate-500 text-[11px] dark:fill-slate-400">
            {diaCorto(datos.at(-1).fecha)}
          </text>
        ) : null}
      </svg>
      {punto ? (
        <p
          className="tabular pointer-events-none absolute top-0 whitespace-nowrap rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs text-white shadow-pop dark:bg-slate-100 dark:text-slate-900"
          style={x(punto) > ancho / 2 ? { right: ancho - x(punto) + 10 } : { left: x(punto) + 10 }}
        >
          <strong>{series.map((s) => String(punto[s.campo]).replace(".", ",")).join("/")}</strong> {unidad} · {diaCorto(punto.fecha)}
          {punto.hora ? ` ${punto.hora}` : ""}
        </p>
      ) : null}
    </div>
  );
}
