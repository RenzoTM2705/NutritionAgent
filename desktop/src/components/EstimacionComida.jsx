import { useEffect, useState } from "react";
import Reglas, { useReglas } from "./Reglas.jsx";
import { NUTRIENTES_EXTRA, cantidadDe, conocido } from "../nutrientes.js";
import { cx, kcal, num } from "../utils.js";
import { Icon, Pill, Spinner } from "../ui.jsx";

const CONFIANZA = {
  alta: { texto: "Confianza alta", tono: "brand" },
  media: { texto: "Confianza media", tono: "slate" },
  baja: { texto: "Confianza baja", tono: "amber" },
};

const MACROS = [
  { campo: "proteina_g", etiqueta: "Proteína", unidad: "g" },
  { campo: "grasa_g", etiqueta: "Grasa", unidad: "g" },
  { campo: "carbo_g", etiqueta: "Carbohidratos", unidad: "g" },
  ...NUTRIENTES_EXTRA.filter((n) => n.campo === "sodio_mg"),
];

/** «35,0 g», «al menos 35,0 g» o «sin datos»; un total incompleto no es exacto. */
export function textoTotal(e, { campo, unidad }) {
  if (conocido(e.total[campo])) return cantidadDe(e.total[campo], unidad);
  if (conocido(e.al_menos[campo])) return `al menos ${cantidadDe(e.al_menos[campo], unidad)}`;
  return "sin datos";
}

export const conCantidad = (i, cantidad) => ({
  ...i,
  cantidad,
  minimo: cantidad,
  maximo: cantidad,
  medida: null,
  exacta: true,
  supuesta: false,
});

/**
 * Estimación editable en el chat. Los cálculos los hace siempre Python
 * (recalcular_estimacion): aquí solo se cambian gramos e ingredientes. Nada se
 * guarda hasta pulsar uno de los dos botones finales.
 */
export default function EstimacionComida({ estimacion: e, guardada, ocupado, calculando, diaTexto, fecha, onCambiar, onAgregar, onGuardar }) {
  const [nuevo, setNuevo] = useState("");
  // Guardado ya está en el registro: sumarlo otra vez lo contaría doble.
  const dia = guardada ? null : fecha || null;
  const reglas = useReglas(
    "reglas_estimacion",
    [e.plato, e.ingredientes, dia],
    JSON.stringify([dia, ...e.ingredientes.map((i) => [i.clave, i.nombre, i.cantidad])]),
  );
  const bloqueado = guardada || ocupado || calculando;
  const conf = CONFIANZA[e.confianza];
  const total = e.total.kcal ?? e.al_menos.kcal;
  const [bajo, alto] = e.rango.kcal || [];
  const conRango = conocido(bajo) && Math.round(bajo) !== Math.round(alto);
  const guardable = e.ingredientes.some((i) => i.clave && i.cantidad);

  const fijar = (indice, cantidad) =>
    onCambiar(e.ingredientes.map((i, n) => (n === indice ? conCantidad(i, cantidad) : i)));

  return (
    <section
      className="mt-3 rounded-2xl bg-slate-100/80 p-4 dark:bg-slate-900"
      aria-label={`Estimación de ${e.plato}`}
      aria-busy={calculando || undefined}
    >
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="font-display text-base font-extrabold text-slate-900 dark:text-white">{e.plato}</p>
          <p className="tabular mt-0.5 text-sm text-slate-600 dark:text-slate-300" aria-live="polite">
            {conocido(total) ? (
              <>
                <span className="font-display text-2xl font-extrabold text-slate-950 dark:text-white">
                  {conocido(e.total.kcal) ? "" : "al menos "}
                  {kcal(total)}
                </span>{" "}
                kcal
                {conRango ? <span className="text-slate-500 dark:text-slate-400"> · entre {kcal(bajo)} y {kcal(alto)}</span> : null}
              </>
            ) : (
              "Sin datos para calcular"
            )}
          </p>
        </div>
        <Pill tone={conf.tono} title={e.motivos.join(" ") || undefined}>
          {calculando ? <Spinner className="!h-3 !w-3" /> : null}
          {conf.texto}
        </Pill>
      </div>

      <dl className="tabular mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {MACROS.map((n) => (
          <div key={n.campo} className="flex gap-1.5">
            <dt className="text-slate-500 dark:text-slate-400">{n.etiqueta}</dt>
            <dd className="font-medium text-slate-700 dark:text-slate-200">{textoTotal(e, n)}</dd>
          </div>
        ))}
      </dl>

      {e.pregunta && !guardada ? (
        <div className="mt-4">
          <p className="text-sm font-semibold text-slate-900 dark:text-white">{e.pregunta.texto}</p>
          {e.pregunta.opciones.length ? (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {e.pregunta.opciones.map((o) => (
                <button
                  key={o.gramos}
                  type="button"
                  disabled={bloqueado}
                  onClick={() => fijar(e.pregunta.indice, o.gramos)}
                  className="rounded-full bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-brand-100 hover:text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 disabled:opacity-50 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-brand-300/10 dark:hover:text-brand-200"
                >
                  {o.texto}
                  {o.texto === `${o.gramos} g` ? null : (
                    <span className="tabular text-slate-500 dark:text-slate-400"> · {o.gramos} g</span>
                  )}
                </button>
              ))}
            </div>
          ) : (
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">Escríbelo en la lista.</p>
          )}
        </div>
      ) : null}

      <ul className="mt-4 divide-y divide-slate-200/80 dark:divide-slate-800">
        {e.ingredientes.map((i, n) => (
          <Fila
            key={`${n}-${i.nombre}`}
            ingrediente={i}
            bloqueado={bloqueado}
            onCantidad={(v) => fijar(n, v)}
            onQuitar={() => onCambiar(e.ingredientes.filter((_, k) => k !== n))}
          />
        ))}
      </ul>

      {!guardada ? (
        <form
          className="mt-3 flex flex-wrap gap-2"
          onSubmit={async (ev) => {
            ev.preventDefault();
            if (nuevo.trim() && (await onAgregar(nuevo.trim()))) setNuevo("");
          }}
        >
          <input
            className="input min-w-0 flex-1 basis-40"
            value={nuevo}
            onChange={(ev) => setNuevo(ev.target.value)}
            placeholder="Añadir otro ingrediente"
            aria-label="Añadir otro ingrediente"
            maxLength={80}
            disabled={bloqueado}
          />
          <button type="submit" className="btn-ghost shrink-0" disabled={bloqueado || !nuevo.trim()}>
            <Icon name="plus" size={15} /> Añadir
          </button>
        </form>
      ) : null}

      <Reglas reglas={reglas} titulo="Con tus límites" className="mt-4" />

      {e.motivos.length ? (
        <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">{e.motivos.join(" ")}</p>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {guardada ? (
          <p className="flex items-center gap-1.5 text-sm font-semibold text-brand-800 dark:text-brand-300">
            <Icon name="check" size={15} /> {guardada === "registrada" ? "Guardada y registrada" : "Receta guardada"}
          </p>
        ) : (
          <>
            <button type="button" className="btn-primary" disabled={bloqueado || !guardable} onClick={() => onGuardar(true)}>
              <Icon name="check" size={15} /> Guardar y registrar {diaTexto}
            </button>
            <button type="button" className="btn-quiet" disabled={bloqueado || !guardable} onClick={() => onGuardar(false)}>
              Solo guardar la receta
            </button>
          </>
        )}
      </div>
    </section>
  );
}

/** Un ingrediente editable. Con ``onAlimento`` también se puede cambiar de alimento. */
export function Fila({ ingrediente: i, bloqueado, onCantidad, onQuitar, onAlimento }) {
  const [otro, setOtro] = useState(null);
  const inicial = i.cantidad == null ? "" : String(Math.round(i.cantidad));
  const [valor, setValor] = useState(inicial);
  useEffect(() => setValor(inicial), [inicial]);

  // Se aplica al salir o con Enter, no en cada tecla.
  const aplicar = () => {
    const v = Number(valor.replace(",", "."));
    if (valor === inicial) return;
    if (v > 0 && v <= 10000) onCantidad(v);
    else setValor(inicial);
  };

  return (
    <li className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1.5 py-2.5">
      <div className={cx("min-w-0 flex-1", onAlimento ? "basis-24" : "basis-40")}>
        <p className="truncate text-sm font-medium text-slate-800 dark:text-slate-100" title={i.texto || undefined}>
          {i.texto || i.nombre}
        </p>
        <p className={cx("text-xs", i.aviso ? "text-amber-800 dark:text-amber-200/90" : "text-slate-500 dark:text-slate-400")}>
          {(i.texto && i.aviso ? [i.alimento || i.nombre, i.aviso].join(": ") : i.aviso) ||
            [
              i.texto || i.alimento !== i.nombre ? i.alimento : null,
              i.medida ? `${i.supuesta ? "supuse " : ""}${i.medida}` : null,
              i.fuente,
            ]
              .filter(Boolean)
              .join(" · ")}
        </p>
      </div>
      {onAlimento ? (
        <button
          type="button"
          className="btn-icon"
          onClick={() => setOtro(otro === null ? i.alimento || i.nombre : null)}
          disabled={bloqueado}
          aria-expanded={otro !== null}
          aria-label={`Cambiar el alimento de ${i.nombre}`}
          title="Cambiar el alimento"
        >
          <Icon name="edit" size={15} />
        </button>
      ) : null}
      {i.clave ? (
        <>
          <label className="flex shrink-0 items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
            <input
              className="input tabular !w-[4.5rem] !px-2 !py-1.5 text-right"
              inputMode="decimal"
              value={valor}
              onChange={(ev) => setValor(ev.target.value)}
              onBlur={aplicar}
              onKeyDown={(ev) => ev.key === "Enter" && ev.currentTarget.blur()}
              disabled={bloqueado}
              aria-label={`${i.unidad === "ml" ? "Mililitros" : "Gramos"} de ${i.nombre}`}
            />
            <span className="w-4">{i.unidad}</span>
          </label>
          <span className="tabular w-16 shrink-0 text-right text-xs text-slate-600 dark:text-slate-300">
            {i.kcal == null ? "—" : `${num(i.kcal, 0)} kcal`}
          </span>
        </>
      ) : null}
      <button
        type="button"
        className="btn-icon-danger"
        onClick={onQuitar}
        disabled={bloqueado}
        aria-label={`Quitar ${i.nombre}`}
        title="Quitar"
      >
        <Icon name="x" size={15} />
      </button>
      {otro !== null ? (
        <form
          className="flex w-full gap-2"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (otro.trim()) onAlimento(otro.trim());
            setOtro(null);
          }}
        >
          <input
            className="input min-w-0 flex-1 !py-1.5"
            value={otro}
            onChange={(ev) => setOtro(ev.target.value)}
            onFocus={(ev) => ev.target.select()}
            aria-label="Nuevo alimento"
            maxLength={80}
            autoFocus
          />
          <button type="submit" className="btn-ghost shrink-0" disabled={bloqueado || !otro.trim()}>
            Buscar
          </button>
        </form>
      ) : null}
    </li>
  );
}
