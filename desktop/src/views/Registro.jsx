import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { cx, diaCorto, fechaCorta, hoyISO, kcal, num, sumarDias } from "../utils.js";
import { Empty, ErrorBox, Icon, Pill, SectionHeader, Spinner, Stat } from "../ui.jsx";

const RANGOS = [
  { dias: 7, label: "7 días" },
  { dias: 30, label: "30 días" },
  { dias: 90, label: "90 días" },
];

export default function Registro({ refreshKey, notify, onNavigate, setDiaHoy }) {
  const [dias, setDias] = useState(30);
  const [filas, setFilas] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");

  const cargar = useCallback(async () => {
    setCargando(true);
    setError("");
    try {
      const hasta = hoyISO();
      const desde = sumarDias(hasta, -(dias - 1));
      const data = await call("historial", desde, hasta);
      setFilas(data || []);
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
    }
  }, [dias]);

  useEffect(() => {
    cargar();
  }, [cargar, refreshKey]);

  const conDatos = useMemo(
    () => filas.filter((f) => f.total && f.total.kcal !== null && !f.error),
    [filas],
  );
  const maxKcal = useMemo(
    () => Math.max(1, ...conDatos.map((f) => f.total?.kcal || 0)),
    [conDatos],
  );
  const promedio = useMemo(() => {
    if (!conDatos.length) return null;
    const suma = conDatos.reduce(
      (acc, f) => {
        acc.kcal += f.total?.kcal ?? 0;
        acc.prot += f.total?.proteina_g ?? 0;
        acc.carbo += f.total?.carbo_g ?? 0;
        acc.grasa += f.total?.grasa_g ?? 0;
        return acc;
      },
      { kcal: 0, prot: 0, carbo: 0, grasa: 0 },
    );
    const n = conDatos.length;
    // Un nutriente desconocido en cualquier día deja el promedio en "—";
    // nunca se rellena con 0 (regla del motor).
    const completo = (campo) =>
      conDatos.every((f) => f.total?.[campo] !== null && f.total?.[campo] !== undefined);
    return {
      kcal: completo("kcal") ? suma.kcal / n : null,
      prot: completo("proteina_g") ? suma.prot / n : null,
      carbo: completo("carbo_g") ? suma.carbo / n : null,
      grasa: completo("grasa_g") ? suma.grasa / n : null,
    };
  }, [conDatos]);

  const abrirDia = (fecha) => {
    setDiaHoy(fecha);
    onNavigate("hoy");
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Registro"
        subtitle="Historial y evolución de tus días registrados."
        actions={
          <div className="flex rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-700 dark:bg-slate-900">
            {RANGOS.map((r) => (
              <button
                key={r.dias}
                type="button"
                onClick={() => setDias(r.dias)}
                aria-pressed={dias === r.dias}
                className={cx(
                  "rounded-lg px-3 py-1.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50",
                  dias === r.dias
                    ? "bg-brand-700 text-white"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
                )}
              >
                {r.label}
              </button>
            ))}
          </div>
        }
      />

      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          icon="registro"
          label="Días con datos"
          value={conDatos.length}
          unit={`de ${dias}`}
          hint={`${Math.round((conDatos.length / dias) * 100)}% de constancia`}
        />
        <Stat
          icon="fuego"
          label="Promedio calórico"
          value={promedio ? kcal(promedio.kcal) : "—"}
          unit="kcal"
          tone="amber"
        />
        <Stat
          icon="proteina"
          label="Proteína media"
          value={promedio ? num(promedio.prot) : "—"}
          unit="g"
          tone="sky"
        />
        <Stat
          icon="carbo"
          label="Carbohidratos medios"
          value={promedio ? num(promedio.carbo) : "—"}
          unit="g"
          tone="brand"
        />
      </div>

      <div className="card p-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div>
            <p className="text-sm font-bold text-slate-800 dark:text-white">
              Calorías por día
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Cada barra es un día del rango.
            </p>
          </div>
          {cargando ? <Spinner className="text-brand-500" /> : null}
        </div>
        {filas.length === 0 ? (
          <Empty icon="registro" title="Sin historial todavía">
            Registra tus comidas y aquí verás la evolución.
          </Empty>
        ) : (
          <>
            <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-500 dark:text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-brand-600 dark:bg-brand-400" />
                Con datos
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-slate-300 dark:bg-slate-700" />
                Sin datos
              </span>
              {filas.some((f) => !f.error && (f.total?.kcal ?? null) === null && (f.items?.length ?? 0) > 0) ? (
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-amber-400 dark:bg-amber-500" />
                  Incompleto
                </span>
              ) : null}
              {filas.some((f) => f.error) ? (
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-rose-500 dark:bg-rose-400" />
                  Error
                </span>
              ) : null}
            </div>
            <div className="flex h-44 items-end gap-1 overflow-x-auto px-3 pb-1">
              {filas.map((f, i) => {
                const kcalDesconocida = f.total?.kcal === null || f.total?.kcal === undefined;
                const incompleto = kcalDesconocida && (f.items?.length ?? 0) > 0;
                const sinDatos = kcalDesconocida && !incompleto;
                const valor = f.total?.kcal ?? 0;
                const alto = Math.max(2, (valor / maxKcal) * 100);
                const detalle = f.error
                  ? `${f.fecha}: error al calcular`
                  : incompleto
                    ? `${f.fecha}: kcal incompletas`
                    : sinDatos
                      ? `${f.fecha}: sin datos`
                      : `${f.fecha}: ${kcal(valor)} kcal`;
                const paso = Math.max(1, Math.ceil(filas.length / 10));
                const mostrarEtiqueta = i % paso === 0 || i === filas.length - 1;
                return (
                  <button
                    key={f.fecha}
                    type="button"
                    onClick={() => abrirDia(f.fecha)}
                    className="group flex h-full min-w-[10px] flex-1 flex-col items-center justify-end rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50"
                    title={detalle}
                    aria-label={detalle}
                  >
                    <div
                      className={cx(
                        "w-full rounded-t-md transition group-hover:opacity-80",
                        f.error
                          ? "bg-rose-500 dark:bg-rose-400"
                          : incompleto
                            ? "bg-amber-400 dark:bg-amber-500"
                            : sinDatos
                              ? "bg-slate-300 dark:bg-slate-700"
                              : "bg-brand-600 dark:bg-brand-400",
                      )}
                      style={{ height: `${alto}%` }}
                    />
                    <span className="mt-1 hidden whitespace-nowrap text-[10px] text-slate-500 dark:text-slate-400 sm:block">
                      {mostrarEtiqueta ? diaCorto(f.fecha) : "\u00a0"}
                    </span>
                  </button>
                );
              })}
            </div>
          </>
        )}
      </div>

      <div className="card overflow-hidden">
        <div className="border-b border-slate-100 px-4 py-3 dark:border-slate-800">
          <p className="text-sm font-bold text-slate-800 dark:text-white">
            Detalle por día
          </p>
        </div>
        {filas.length === 0 ? (
          <Empty icon="registro" title="Nada que mostrar" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <caption className="sr-only">
                Totales y balance por día del rango seleccionado.
              </caption>
              <thead>
                <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <th scope="col" className="px-4 py-2 font-semibold">Fecha</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Kcal</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Prot.</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Carbo.</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Grasa</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Balance</th>
                  <th scope="col" className="px-4 py-2">
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {[...filas].reverse().map((f) => (
                  <tr
                    key={f.fecha}
                    className="border-b border-slate-50 last:border-0 hover:bg-slate-50/70 dark:border-slate-800/60 dark:hover:bg-slate-800/40"
                  >
                    <td className="px-4 py-2.5">
                      <span className="font-medium text-slate-700 dark:text-slate-200">
                        {fechaCorta(f.fecha)}
                      </span>
                      {f.error ? (
                        <Pill tone="rose" className="ml-2" title={f.error}>
                          Error
                        </Pill>
                      ) : null}
                    </td>
                    <td className="px-4 py-2.5 text-right font-semibold tabular-nums">
                      {kcal(f.total?.kcal)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(f.total?.proteina_g)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(f.total?.carbo_g)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(f.total?.grasa_g)}
                    </td>
                    <td
                      className={cx(
                        "px-4 py-2.5 text-right font-semibold tabular-nums",
                        (f.balance?.balance_kcal || 0) > 0
                          ? "text-amber-600 dark:text-amber-300"
                          : "text-brand-700 dark:text-brand-300",
                      )}
                    >
                      {f.balance?.balance_kcal === null ||
                      f.balance?.balance_kcal === undefined
                        ? "—"
                        : `${f.balance.balance_kcal > 0 ? "+" : ""}${Math.round(f.balance.balance_kcal)}`}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        className="btn-icon"
                        onClick={() => abrirDia(f.fecha)}
                        title="Ver este día"
                        aria-label={`Ver el día ${f.fecha}`}
                      >
                        <Icon name="derecha" size={16} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
