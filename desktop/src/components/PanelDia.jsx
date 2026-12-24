import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { UNIDADES, cx, fechaCorta, fechaLarga, hoyISO, kcal, num, slug, sumarDias } from "../utils.js";
import Reglas from "./Reglas.jsx";
import { NUTRIENTES_EXTRA, textoCobertura } from "../nutrientes.js";
import { ErrorBox, Field, Icon, Modal, Spinner, useConfirmar } from "../ui.jsx";

const MACROS = [
  { clave: "proteina_g", meta: "proteina_g", label: "Proteína", color: "bg-sky-400" },
  { clave: "carbo_g", meta: "carbohidratos_g", label: "Carbohidratos", color: "bg-amber-400" },
  { clave: "grasa_g", meta: "grasa_g", label: "Grasa", color: "bg-rose-400" },
];

function porcentaje(valor, meta) {
  if (!meta || valor === null || valor === undefined) return 0;
  return Math.min(100, Math.max(0, (valor / meta) * 100));
}

/**
 * Resumen del día junto al chat: calorías y macros frente a la meta, balance
 * energético y lo registrado, con edición rápida. Reemplaza la vista «Hoy».
 */
export default function PanelDia({
  refreshKey,
  notify,
  onRefresh,
  onNavigate,
  diaHoy,
  setDiaHoy,
  onHistorial,
}) {
  const confirmar = useConfirmar();
  const [resumen, setResumen] = useState(null);
  const [itemsDia, setItemsDia] = useState([]);
  const [alimentos, setAlimentos] = useState([]);
  const [recetas, setRecetas] = useState([]);
  const [objetivos, setObjetivos] = useState(null);
  // Por qué una extensión cambia alguna meta.
  const [notas, setNotas] = useState([]);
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
        call("objetivos_del_dia"),
      ]);
      setResumen(r);
      setItemsDia(its || []);
      setAlimentos(al || []);
      setRecetas(rec || []);
      setObjetivos(obj?.objetivos ?? null);
      setNotas(obj?.notas ?? []);
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
    }
  }, [diaHoy]);

  useEffect(() => {
    cargar();
  }, [cargar, refreshKey]);

  const nombres = useMemo(() => {
    const m = new Map();
    for (const a of alimentos) m.set(`alimento:${a.id}`, a.nombre);
    for (const r of recetas) m.set(`receta:${r.id}`, r.nombre);
    return m;
  }, [alimentos, recetas]);

  const nombreRef = (it) =>
    nombres.get(`${it.ref_tipo === "receta" ? "receta" : "alimento"}:${it.ref_id}`) ||
    (it.ref_tipo === "receta" ? `Receta: ${it.ref_id}` : it.ref_id);

  const abrirNuevo = () => {
    if (!alimentos.length) {
      notify("Primero guarda un alimento: pídeselo al agente o créalo en Alimentación.", "info");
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
      nombre: nombreRef(it),
      cantidad: it.cantidad,
      unidad: it.unidad,
      etiqueta: it.etiqueta || "",
    });
    setModal("editar");
  };

  const guardar = async (e) => {
    e?.preventDefault?.();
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
        notify("Agregado al día");
      } else {
        await call(
          "editar_item",
          form.indice,
          diaHoy,
          Number(form.cantidad),
          form.unidad,
          form.etiqueta,
        );
        notify("Cambios guardados");
      }
      setModal(null);
      onRefresh();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const eliminar = async (it) => {
    const ok = await confirmar({
      titulo: "Quitar del registro",
      mensaje: `¿Quitar «${nombreRef(it)}» (${num(it.cantidad, 0)} ${it.unidad}) del ${fechaCorta(diaHoy)}?`,
      accion: "Quitar",
      peligro: true,
    });
    if (!ok) return;
    try {
      await call("eliminar_item", it.indice, diaHoy);
      notify("Quitado del registro");
      onRefresh();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const total = resumen?.total || {};
  const balance = resumen?.balance;
  const esHoy = diaHoy === hoyISO();
  const metaKcal = objetivos?.kcal_diarias;
  const restante = metaKcal && total.kcal !== null && total.kcal !== undefined ? metaKcal - total.kcal : null;

  const alimentosFiltrados = useMemo(() => {
    // Sin distinguir tildes ni mayúsculas: "platano" encuentra "Plátano".
    const q = slug(form.busqueda || "");
    if (!q) return alimentos;
    return alimentos.filter((a) => slug(a.nombre).includes(q));
  }, [alimentos, form.busqueda]);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-1 px-4 pb-3 pt-4">
        <button
          type="button"
          className="btn-icon"
          onClick={() => setDiaHoy(sumarDias(diaHoy, -1))}
          aria-label="Día anterior"
        >
          <Icon name="izquierda" size={16} />
        </button>
        <label className="relative min-w-0 flex-1 cursor-pointer text-center">
          <span className="block font-display text-base font-extrabold text-slate-900 dark:text-white">
            {esHoy ? "Hoy" : fechaCorta(diaHoy)}
          </span>
          <span className="block truncate text-xs text-slate-500 dark:text-slate-400">
            {fechaLarga(diaHoy)}
          </span>
          <input
            type="date"
            value={diaHoy}
            max={hoyISO()}
            onChange={(e) => e.target.value && setDiaHoy(e.target.value)}
            aria-label="Elegir fecha"
            className="absolute inset-0 cursor-pointer opacity-0"
          />
        </label>
        <button
          type="button"
          className="btn-icon"
          onClick={() => setDiaHoy(sumarDias(diaHoy, 1))}
          disabled={diaHoy >= hoyISO()}
          aria-label="Día siguiente"
        >
          <Icon name="derecha" size={16} />
        </button>
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto px-4 pb-4">
        {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}
        {resumen?.error ? (
          <ErrorBox>
            Hay un registro que no se puede calcular: {resumen.error}. Edítalo o quítalo.
          </ErrorBox>
        ) : null}

        <section aria-labelledby="panel-kcal" className="surface p-4">
          <h2 id="panel-kcal" className="sr-only">
            Calorías
          </h2>
          <div className="flex items-baseline justify-between gap-2">
            <p className="tabular font-display text-[34px] font-extrabold leading-none text-slate-950 dark:text-white">
              {kcal(total.kcal)}
              <span className="ml-1 font-sans text-sm font-semibold text-slate-500 dark:text-slate-400">
                kcal
              </span>
            </p>
            {cargando ? <Spinner className="text-brand-600 dark:text-brand-300" /> : null}
          </div>
          <div className="meter mt-3">
            <span
              className={cx(
                restante !== null && restante < 0 ? "bg-amber-400" : "bg-brand-500 dark:bg-brand-300",
              )}
              style={{ width: `${porcentaje(total.kcal, metaKcal)}%` }}
            />
          </div>
          <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
            {metaKcal ? (
              restante !== null && restante >= 0 ? (
                <>
                  Te quedan <strong className="tabular text-slate-800 dark:text-slate-100">{kcal(restante)} kcal</strong> de {kcal(metaKcal)}
                </>
              ) : restante !== null ? (
                <>
                  <strong className="tabular text-amber-700 dark:text-amber-300">{kcal(-restante)} kcal</strong> por encima de tu meta de {kcal(metaKcal)}
                </>
              ) : (
                `Meta: ${kcal(metaKcal)} kcal`
              )
            ) : (
              <button
                type="button"
                className="font-semibold text-brand-700 underline decoration-brand-500/40 underline-offset-2 dark:text-brand-300"
                onClick={() => onNavigate?.("configuracion", "objetivos")}
              >
                Define tu meta diaria
              </button>
            )}
          </p>

          <dl className="mt-4 space-y-3">
            {MACROS.map((m) => {
              const valor = total[m.clave];
              const meta = objetivos?.[m.meta];
              return (
                <div key={m.clave}>
                  <div className="flex items-baseline justify-between text-xs">
                    <dt className="font-semibold text-slate-600 dark:text-slate-300">{m.label}</dt>
                    <dd className="tabular text-slate-500 dark:text-slate-400">
                      <span className="font-semibold text-slate-800 dark:text-slate-100">{num(valor, 0)}</span>
                      {meta ? ` / ${num(meta, 0)}` : ""} g
                    </dd>
                  </div>
                  <div className="meter mt-1.5 !h-1">
                    <span className={m.color} style={{ width: `${porcentaje(valor, meta || Math.max(valor || 0, 1))}%`, opacity: meta ? 1 : 0.35 }} />
                  </div>
                </div>
              );
            })}
          </dl>
          {notas.map((n) => (
            <p key={n} className="mt-3 text-xs leading-5 text-slate-500 dark:text-slate-400">
              {n}
            </p>
          ))}
        </section>

        {resumen?.extensiones_danadas?.length ? (
          <ErrorBox>
            Una extensión que tenías activa no se puede leer y sus límites no se están vigilando. Revísala en
            Configuración → Extensiones.
          </ErrorBox>
        ) : null}
        <Reglas reglas={resumen?.reglas} titulo="Límites de tus extensiones" />

        <OtrosNutrientes cobertura={resumen?.cobertura} />

        <section aria-labelledby="panel-balance">
          <h2 id="panel-balance" className="mb-2 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
            Balance energético
          </h2>
          {balance && !balance.error ? (
            <dl className="grid grid-cols-3 gap-2 text-center">
              {[
                ["Consumo", kcal(balance.consumo_kcal)],
                ["Gasto", kcal(balance.gasto_kcal)],
                [
                  "Balance",
                  balance.balance_kcal === null || balance.balance_kcal === undefined
                    ? "—"
                    : `${balance.balance_kcal > 0 ? "+" : ""}${Math.round(balance.balance_kcal)}`,
                ],
              ].map(([etiqueta, valor], i) => (
                <div key={etiqueta} className="rounded-xl bg-slate-100 px-2 py-2 dark:bg-slate-900">
                  <dt className="text-[11px] text-slate-500 dark:text-slate-400">{etiqueta}</dt>
                  <dd
                    className={cx(
                      "tabular text-sm font-bold",
                      i === 2 && (balance.balance_kcal || 0) > 0
                        ? "text-amber-700 dark:text-amber-300"
                        : i === 2
                          ? "text-brand-700 dark:text-brand-300"
                          : "text-slate-800 dark:text-slate-100",
                    )}
                  >
                    {valor}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Completa tu{" "}
              <button
                type="button"
                className="font-semibold text-brand-700 underline decoration-brand-500/40 underline-offset-2 dark:text-brand-300"
                onClick={() => onNavigate?.("configuracion", "perfil")}
              >
                perfil
              </button>{" "}
              para estimar tu gasto diario.
            </p>
          )}
        </section>

        <section aria-labelledby="panel-comidas">
          <div className="mb-2 flex items-center justify-between">
            <h2 id="panel-comidas" className="text-[13px] font-semibold text-slate-600 dark:text-slate-300">
              Comidas registradas
              <span className="ml-1.5 font-normal text-slate-400">{itemsDia.length || ""}</span>
            </h2>
            <button type="button" className="btn-quiet !px-2 !py-1 text-xs" onClick={abrirNuevo}>
              <Icon name="plus" size={14} /> Agregar
            </button>
          </div>
          {itemsDia.length === 0 && !cargando ? (
            <p className="rounded-xl border border-dashed border-slate-300 px-3 py-4 text-center text-xs leading-relaxed text-slate-500 dark:border-slate-800 dark:text-slate-400">
              Nada registrado {esHoy ? "hoy" : "este día"}. Cuéntaselo al agente: «almorcé 150 g de arroz con pollo».
            </p>
          ) : (
            <ul className="-mx-1 space-y-0.5">
              {itemsDia.map((it) => (
                <li
                  key={`${it.indice}-${it.ref_id}`}
                  className="group flex items-center gap-2 rounded-xl px-2 py-2 hover:bg-slate-200/50 dark:hover:bg-slate-900"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-slate-800 dark:text-slate-100">
                      {nombreRef(it)}
                    </p>
                    <p className="tabular text-xs text-slate-500 dark:text-slate-400">
                      {num(it.cantidad, 0)} {it.unidad}
                      {it.etiqueta ? ` · ${it.etiqueta}` : ""}
                      {it.error ? (
                        <span className="ml-1 font-semibold text-rose-600 dark:text-rose-300">· no calculable</span>
                      ) : null}
                    </p>
                  </div>
                  <span className="tabular text-sm font-semibold text-slate-700 group-hover:hidden group-focus-within:hidden dark:text-slate-200">
                    {kcal(it.kcal)}
                  </span>
                  <div className="hidden gap-0.5 group-hover:flex group-focus-within:flex">
                    <button
                      type="button"
                      className="btn-icon !h-7 !w-7"
                      onClick={() => abrirEditar(it)}
                      aria-label={`Editar ${nombreRef(it)}`}
                    >
                      <Icon name="edit" size={15} />
                    </button>
                    <button
                      type="button"
                      className="btn-icon-danger !h-7 !w-7"
                      onClick={() => eliminar(it)}
                      aria-label={`Quitar ${nombreRef(it)}`}
                    >
                      <Icon name="trash" size={15} />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <div className="border-t border-slate-200/80 p-3 dark:border-slate-800/80">
        <button type="button" className="btn-quiet w-full" onClick={onHistorial}>
          <Icon name="historial" size={16} /> Ver historial
        </button>
      </div>

      <Modal
        open={modal !== null}
        onClose={() => setModal(null)}
        title={modal === "nuevo" ? "Agregar al día" : `Editar «${form.nombre || ""}»`}
        compact
        footer={
          <>
            <button type="button" className="btn-ghost" onClick={() => setModal(null)}>
              Cancelar
            </button>
            <button type="button" className="btn-primary" onClick={guardar} disabled={guardando}>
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
                    setForm({ ...form, alimento_id: e.target.value, unidad: a?.unidad_base || form.unidad });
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
          ) : null}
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

/**
 * Sodio, potasio, etc. Un total al que le faltan alimentos se muestra como
 * mínimo, para que nunca parezca que se está por debajo de un límite.
 */
function OtrosNutrientes({ cobertura }) {
  const filas = NUTRIENTES_EXTRA.map((n) => ({
    ...n,
    c: cobertura?.[n.campo],
    texto: textoCobertura(cobertura?.[n.campo], n.unidad),
  }));
  const conDatos = filas.filter((f) => f.texto);
  if (!conDatos.length) return null;
  const sinDatos = filas.filter((f) => !f.texto).map((f) => f.etiqueta.toLowerCase());
  return (
    <section aria-labelledby="panel-otros">
      <h2 id="panel-otros" className="mb-2 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
        Minerales y otros
      </h2>
      <dl className="space-y-1.5 text-xs">
        {conDatos.map((f) => (
          <div key={f.campo} className="flex items-baseline justify-between gap-3">
            <dt className="text-slate-600 dark:text-slate-300">{f.etiqueta}</dt>
            <dd className="tabular text-right text-slate-500 dark:text-slate-400">
              <span className="font-semibold text-slate-800 dark:text-slate-100">{f.texto}</span>
              {f.c.faltan ? ` · ${f.c.faltan === 1 ? "falta 1" : `faltan ${f.c.faltan}`}` : ""}
            </dd>
          </div>
        ))}
      </dl>
      {conDatos.some((f) => f.c.faltan) || sinDatos.length ? (
        <p className="mt-2 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
          {conDatos.some((f) => f.c.faltan)
            ? "«Al menos»: hay comidas sin ese dato, así que el total real puede ser mayor. "
            : ""}
          {sinDatos.length ? `Sin datos de ${sinDatos.join(", ")}.` : ""}
        </p>
      ) : null}
    </section>
  );
}
