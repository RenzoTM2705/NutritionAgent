import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { cx, fechaCorta, hoyISO, kcal, num, sumarDias } from "../utils.js";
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
    const suma = conDatos.reduce((acc, f) => {
      acc.kcal += f.total?.kcal || 0;
      acc.prot += f.total?.proteina_g || 0;
      acc.carbo += f.total?.carbo_g || 0;
      acc.grasa += f.total?.grasa_g || 0;
      return acc;
    }, { kcal: 0, prot: 0, carbo: 0, grasa: 0 });
    const n = conDatos.length;
    return {
      kcal: suma.kcal / n,
      prot: suma.prot / n,
      carbo: suma.carbo / n,
      grasa: suma.grasa / n,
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
                onClick={() => setDias(r.dias)}
                className={cx(
                  "rounded-lg px-3 py-1.5 text-sm font-semibold transition",
                  dias === r.dias
                    ? "bg-brand-600 text-white"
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
        <div className="mb-3 flex items-center justify-between">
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
          <div className="flex h-44 items-end gap-1 overflow-x-auto pb-1">
            {filas.map((f) => {
              const valor = f.total?.kcal || 0;
              const alto = Math.max(2, (valor / maxKcal) * 100);
              return (
                <button
                  key={f.fecha}
                  onClick={() => abrirDia(f.fecha)}
                  className="group flex h-full min-w-[10px] flex-1 flex-col items-center justify-end"
                  title={`${f.fecha}: ${kcal(valor)} kcal`}
                >
                  <div
                    className={cx(
                      "w-full rounded-t-md transition group-hover:opacity-80",
                      f.error
                        ? "bg-rose-400 dark:bg-rose-500"
                        : valor > 0
                          ? "bg-brand-500 dark:bg-brand-400"
                          : "bg-slate-200 dark:bg-slate-700",
                    )}
                    style={{ height: `${alto}%` }}
                  />
                  <span className="mt-1 hidden text-[9px] text-slate-400 sm:block">
                    {fechaCorta(f.fecha).split(" ")[0]}
                  </span>
                </button>
              );
            })}
          </div>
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
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <th className="px-4 py-2 font-semibold">Fecha</th>
                  <th className="px-4 py-2 text-right font-semibold">Kcal</th>
                  <th className="px-4 py-2 text-right font-semibold">Prot.</th>
                  <th className="px-4 py-2 text-right font-semibold">Carbo.</th>
                  <th className="px-4 py-2 text-right font-semibold">Grasa</th>
                  <th className="px-4 py-2 text-right font-semibold">Balance</th>
                  <th className="px-4 py-2" />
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
                        <Pill tone="rose" className="ml-2">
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
                          : "text-brand-600 dark:text-brand-300",
                      )}
                    >
                      {f.balance?.balance_kcal === null ||
                      f.balance?.balance_kcal === undefined
                        ? "—"
                        : `${f.balance.balance_kcal > 0 ? "+" : ""}${Math.round(f.balance.balance_kcal)}`}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
                        onClick={() => abrirDia(f.fecha)}
                        title="Ver este día"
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
