import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { UNIDADES, cx, fechaCorta, kcal, num, slug, sumarDias, hoyISO } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Field,
  Icon,
  Modal,
  Pill,
  SectionHeader,
  Spinner,
  Stat,
  useConfirmar,
} from "../ui.jsx";

export default function Hoy({
  refreshKey,
  notify,
  onRefresh,
  onNavigate,
  diaHoy,
  setDiaHoy,
}) {
  const confirmar = useConfirmar();
  const [resumen, setResumen] = useState(null);
  const [itemsDia, setItemsDia] = useState([]);
  const [alimentos, setAlimentos] = useState([]);
  const [recetas, setRecetas] = useState([]);
  const [objetivos, setObjetivos] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [modal, setModal] = useState(null); // 'nuevo' | 'editar'
  const [form, setForm] = useState({});
  const [guardando, setGuardando] = useState(false);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError("");
    try {
      const [r, its, al, rec, obj] = await Promise.all([
        call("resumen_dia", diaHoy),
        call("items_crudos", diaHoy),
        call("alimentos"),
        call("recetas"),
        call("objetivos"),
      ]);
      setResumen(r);
      setItemsDia(its || []);
      setAlimentos(al || []);
      setRecetas(rec || []);
      setObjetivos(obj);
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
    }
  }, [diaHoy]);

  useEffect(() => {
    cargar();
  }, [cargar, refreshKey]);

  const porId = useMemo(() => {
    const m = new Map();
    for (const a of alimentos) m.set(a.id, a);
    return m;
  }, [alimentos]);

  const recetasPorId = useMemo(() => {
    const m = new Map();
    for (const r of recetas) m.set(r.id, r);
    return m;
  }, [recetas]);

  const nombreRef = (it) => {
    if (it.ref_tipo === "receta") {
      return recetasPorId.get(it.ref_id)?.nombre || `Receta: ${it.ref_id}`;
    }
    return porId.get(it.ref_id)?.nombre || it.ref_id;
  };

  const abrirNuevo = () => {
    if (!alimentos.length) {
      notify("Crea un alimento antes de registrarlo.", "info");
      onNavigate?.("alimentos");
      return;
    }
    const primero = alimentos[0];
    setForm({
      alimento_id: primero?.id || "",
      cantidad: 100,
      unidad: primero?.unidad_base || "g",
      etiqueta: "",
      busqueda: "",
    });
    setModal("nuevo");
  };

  const abrirEditar = (it) => {
    setForm({
      indice: it.indice,
      cantidad: it.cantidad,
      unidad: it.unidad,
      etiqueta: it.etiqueta || "",
    });
    setModal("editar");
  };

  const guardar = async (e) => {
    e.preventDefault();
    setGuardando(true);
    try {
      if (modal === "nuevo") {
        if (!form.alimento_id) throw new Error("Elige un alimento.");
        await call(
          "agregar_item",
          form.alimento_id,
          Number(form.cantidad),
          form.unidad,
          form.etiqueta || null,
          diaHoy,
        );
        notify("Alimento agregado al día");
      } else {
        await call(
          "editar_item",
          form.indice,
          diaHoy,
          Number(form.cantidad),
          form.unidad,
          form.etiqueta,
        );
        notify("Item actualizado");
      }
      setModal(null);
      await cargar();
      onRefresh();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const eliminar = async (it) => {
    const ok = await confirmar({
      titulo: "Eliminar del registro",
      mensaje: `¿Quitar «${nombreRef(it)}» (${num(it.cantidad, 0)} ${it.unidad}) del registro de ${fechaCorta(diaHoy)}?`,
      accion: "Eliminar",
      peligro: true,
    });
    if (!ok) return;
    try {
      await call("eliminar_item", it.indice, diaHoy);
      notify("Item eliminado");
      await cargar();
      onRefresh();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const total = resumen?.total || {};
  const balance = resumen?.balance;
  const esHoy = diaHoy === hoyISO();

  const alimentosFiltrados = useMemo(() => {
    // Sin distinguir tildes ni mayúsculas: "platano" encuentra "Plátano".
    const q = slug(form.busqueda || "");
    if (!q) return alimentos;
    return alimentos.filter((a) => slug(a.nombre).includes(q));
  }, [alimentos, form.busqueda]);

  return (
    <div className="space-y-4">
      <SectionHeader
        title={esHoy ? "Hoy" : fechaCorta(diaHoy)}
        subtitle={
          esHoy
            ? "Resumen del día y registro rápido."
            : "Estás viendo un día anterior."
        }
        actions={
          <>
            <div className="flex items-center rounded-xl border border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900">
              <button
                type="button"
                className="rounded-l-xl px-2.5 py-2 text-slate-500 hover:text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50 dark:hover:text-white"
                onClick={() => setDiaHoy(sumarDias(diaHoy, -1))}
                aria-label="Día anterior"
              >
                <Icon name="derecha" size={16} className="rotate-180" />
              </button>
              <input
                type="date"
                value={diaHoy}
                onChange={(e) => e.target.value && setDiaHoy(e.target.value)}
                aria-label="Fecha del registro"
                className="border-x border-slate-200 bg-transparent px-2 py-1.5 text-sm text-slate-700 outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50 dark:border-slate-700 dark:text-slate-200"
              />
              <button
                type="button"
                className="rounded-r-xl px-2.5 py-2 text-slate-500 hover:text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50 disabled:opacity-30 dark:hover:text-white"
                onClick={() => setDiaHoy(sumarDias(diaHoy, 1))}
                disabled={diaHoy >= hoyISO()}
                aria-label="Día siguiente"
              >
                <Icon name="derecha" size={16} />
              </button>
            </div>
            <button type="button" className="btn-primary" onClick={abrirNuevo}>
              <Icon name="plus" size={17} /> Agregar alimento
            </button>
          </>
        }
      />

      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}
      {resumen?.error ? (
        <ErrorBox>
          Hay un item que no se puede calcular: {resumen.error}. Edítalo o
          elimínalo para recuperar los totales.
        </ErrorBox>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          icon="fuego"
          label="Calorías"
          value={kcal(total.kcal)}
          unit="kcal"
          hint={
            objetivos?.kcal_diarias
              ? `Meta: ${kcal(objetivos.kcal_diarias)} kcal`
              : "Sin meta configurada"
          }
        />
        <Stat
          icon="proteina"
          label="Proteína"
          value={num(total.proteina_g)}
          unit="g"
          tone="sky"
          hint={objetivos?.proteina_g ? `Meta: ${num(objetivos.proteina_g)} g` : undefined}
        />
        <Stat
          icon="carbo"
          label="Carbohidratos"
          value={num(total.carbo_g)}
          unit="g"
          tone="amber"
          hint={
            objetivos?.carbohidratos_g
              ? `Meta: ${num(objetivos.carbohidratos_g)} g`
              : undefined
          }
        />
        <Stat
          icon="grasa"
          label="Grasa"
          value={num(total.grasa_g)}
          unit="g"
          tone="rose"
          hint={objetivos?.grasa_g ? `Meta: ${num(objetivos.grasa_g)} g` : undefined}
        />
      </div>

      <div className="card p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="rounded-xl bg-brand-50 p-2 text-brand-700 dark:bg-brand-900/30 dark:text-brand-300">
              <Icon name="balanza" size={19} />
            </span>
            <div>
              <p className="text-sm font-bold text-slate-800 dark:text-white">
                Balance energético
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {balance && !balance.error
                  ? `Fuente: ${balance.fuente}`
                  : "Completa tu perfil para estimar el gasto diario."}
              </p>
            </div>
          </div>
          {balance && !balance.error ? (
            <div className="flex flex-wrap gap-5 text-sm">
              <div>
                <p className="text-xs text-slate-500 dark:text-slate-400">Consumo</p>
                <p className="font-bold tabular-nums">{kcal(balance.consumo_kcal)} kcal</p>
              </div>
              <div>
                <p className="text-xs text-slate-500 dark:text-slate-400">Gasto (TDEE)</p>
                <p className="font-bold tabular-nums">{kcal(balance.gasto_kcal)} kcal</p>
              </div>
              <div>
                <p className="text-xs text-slate-500 dark:text-slate-400">Balance</p>
                <p
                  className={cx(
                    "font-bold tabular-nums",
                    (balance.balance_kcal || 0) > 0
                      ? "text-amber-600 dark:text-amber-300"
                      : "text-brand-700 dark:text-brand-300",
                  )}
                >
                  {balance.balance_kcal === null || balance.balance_kcal === undefined
                    ? "—"
                    : `${balance.balance_kcal > 0 ? "+" : ""}${Math.round(balance.balance_kcal)} kcal`}
                </p>
              </div>
            </div>
          ) : (
            <span className="text-xs text-slate-400 dark:text-slate-500">
              Sin perfil configurado
            </span>
          )}
        </div>
        {balance?.notas?.length ? (
          <ul className="mt-3 space-y-1 border-t border-slate-100 pt-2 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
            {balance.notas.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        ) : null}
      </div>

      <div className="card overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <p className="text-sm font-bold text-slate-800 dark:text-white">
              Registro del día
            </p>
            <Pill tone="slate">
              {itemsDia.length} {itemsDia.length === 1 ? "item" : "items"}
            </Pill>
            {resumen?.fuente && resumen.fuente !== "desconocido" ? (
              <Pill tone="brand">{resumen.fuente}</Pill>
            ) : null}
          </div>
          {cargando ? <Spinner className="text-brand-500" /> : null}
        </div>

        {itemsDia.length === 0 && !cargando ? (
          <Empty icon="alimentos" title="Aún no hay alimentos registrados">
            Usa “Agregar alimento” o pídeselo al asistente: “agregué 150 g de
            arroz”.
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <caption className="sr-only">
                Alimentos y recetas registrados el día seleccionado.
              </caption>
              <thead>
                <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <th scope="col" className="px-4 py-2 font-semibold">#</th>
                  <th scope="col" className="px-4 py-2 font-semibold">Alimento</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Cantidad</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Kcal</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Prot.</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Carbo.</th>
                  <th scope="col" className="px-4 py-2 text-right font-semibold">Grasa</th>
                  <th scope="col" className="px-4 py-2">
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {itemsDia.map((it) => (
                  <tr
                    key={`${it.indice}-${it.ref_id}`}
                    className="border-b border-slate-50 last:border-0 hover:bg-slate-50/70 dark:border-slate-800/60 dark:hover:bg-slate-800/40"
                  >
                    <td className="px-4 py-2.5 text-slate-400">{it.indice}</td>
                    <td className="px-4 py-2.5">
                      <p className="font-medium text-slate-800 dark:text-slate-100">
                        {nombreRef(it)}
                      </p>
                      {it.etiqueta ? (
                        <span className="text-xs text-slate-500 dark:text-slate-400">
                          {it.etiqueta}
                        </span>
                      ) : null}
                      {it.error ? (
                        <span className="ml-2 text-xs font-semibold text-rose-600 dark:text-rose-300">
                          no calculable
                        </span>
                      ) : null}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(it.cantidad, 0)} {it.unidad}
                    </td>
                    <td className="px-4 py-2.5 text-right font-semibold tabular-nums">
                      {kcal(it.kcal)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(it.proteina_g)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(it.carbo_g)}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-slate-600 dark:text-slate-300">
                      {num(it.grasa_g)}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex justify-end gap-1">
                        <button
                          type="button"
                          className="btn-icon"
                          onClick={() => abrirEditar(it)}
                          title="Editar"
                          aria-label={`Editar ${nombreRef(it)}`}
                        >
                          <Icon name="edit" size={16} />
                        </button>
                        <button
                          type="button"
                          className="btn-icon-danger"
                          onClick={() => eliminar(it)}
                          title="Eliminar"
                          aria-label={`Eliminar ${nombreRef(it)}`}
                        >
                          <Icon name="trash" size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal
        open={modal !== null}
        onClose={() => setModal(null)}
        title={modal === "nuevo" ? "Agregar alimento" : "Editar item"}
        footer={
          <>
            <button type="button" className="btn-ghost" onClick={() => setModal(null)}>
              Cancelar
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={guardar}
              disabled={guardando}
            >
              {guardando ? <Spinner /> : <Icon name="check" size={16} />}
              {modal === "nuevo" ? "Agregar" : "Guardar"}
            </button>
          </>
        }
      >
        <form className="space-y-4" onSubmit={guardar}>
          {modal === "nuevo" ? (
            <>
              <Field label="Buscar alimento">
                <div className="relative">
                  <Icon name="search" size={16} className="pointer-events-none absolute left-3 top-2.5 text-slate-400" />
                  <input
                    className="input pl-9"
                    value={form.busqueda || ""}
                    onChange={(e) => setForm({ ...form, busqueda: e.target.value })}
                    placeholder="Escribe parte del nombre…"
                  />
                </div>
              </Field>
              <Field label="Alimento">
                <select
                  className="input"
                  value={form.alimento_id}
                  onChange={(e) => {
                    const a = alimentos.find((x) => x.id === e.target.value);
                    setForm({
                      ...form,
                      alimento_id: e.target.value,
                      unidad: a?.unidad_base || form.unidad,
                    });
                  }}
                >
                  <option value="">Selecciona…</option>
                  {alimentosFiltrados.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.nombre} — {kcal(a.kcal_por_100)} kcal/100
                    </option>
                  ))}
                </select>
              </Field>
            </>
          ) : (
            <p className="rounded-xl bg-slate-50 px-3 py-2 text-sm text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              Editando el item #{form.indice} de {fechaCorta(diaHoy)}.
            </p>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Cantidad">
              <input
                type="number"
                min="0.1"
                step="0.1"
                className="input"
                value={form.cantidad ?? ""}
                onChange={(e) => setForm({ ...form, cantidad: e.target.value })}
                required
              />
            </Field>
            <Field label="Unidad">
              <select
                className="input"
                value={form.unidad || "g"}
                onChange={(e) => setForm({ ...form, unidad: e.target.value })}
              >
                {UNIDADES.map((u) => (
                  <option key={u.value} value={u.value}>
                    {u.label}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Field label="Etiqueta (opcional)" hint="Ej.: desayuno, post-entreno.">
            <input
              className="input"
              value={form.etiqueta || ""}
              onChange={(e) => setForm({ ...form, etiqueta: e.target.value })}
              placeholder="desayuno"
            />
          </Field>
        </form>
      </Modal>
    </div>
  );
}
