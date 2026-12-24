import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { NUTRIENTES_EXTRA, conocido, textoCobertura } from "../nutrientes.js";
import { UNIDADES, cx, hoyISO, kcal, num, slug } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Field,
  Icon,
  Modal,
  Spinner,
  useConfirmar,
} from "../ui.jsx";

const VACIA = {
  id: "",
  nombre: "",
  rendimiento_porciones: 1,
  notas: "",
  ingredientes: [],
};

// Replica app/core/units.py: sin densidades inventadas (g y ml no se mezclan).
function cantidadEnBase(ing, alimento) {
  const cantidad = Number(ing.cantidad);
  if (!Number.isFinite(cantidad) || cantidad <= 0) return null;
  if (ing.unidad === alimento.unidad_base) return cantidad;
  if (ing.unidad === "unidad" || ing.unidad === "porcion") {
    const ref = alimento.peso_referencia_g;
    return ref === null || ref === undefined ? null : cantidad * Number(ref);
  }
  return null;
}

export default function Recetas({ refreshKey, notify, onRefresh, preguntar, diaHoy }) {
  const [recetas, setRecetas] = useState([]);
  const [alimentos, setAlimentos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [modal, setModal] = useState(null);
  const [editando, setEditando] = useState(false);
  const [form, setForm] = useState(VACIA);
  const [guardando, setGuardando] = useState(false);
  const [elegida, setElegida] = useState(null);
  const [registrando, setRegistrando] = useState(false);
  const confirmar = useConfirmar();

  const cargar = useCallback(async () => {
    setCargando(true);
    setError("");
    try {
      const [rs, als] = await Promise.all([
        call("recetas"),
        call("alimentos"),
      ]);
      setRecetas(rs || []);
      setAlimentos(als || []);
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar, refreshKey]);

  const porId = useMemo(() => {
    const m = new Map();
    for (const a of alimentos) m.set(a.id, a);
    return m;
  }, [alimentos]);

  const abrirNueva = () => {
    setForm({ ...VACIA, ingredientes: [] });
    setEditando(false);
    setModal("form");
  };

  const abrirEditar = (r) => {
    setForm({
      id: r.id,
      nombre: r.nombre || "",
      rendimiento_porciones: r.rendimiento_porciones ?? 1,
      notas: r.notas || "",
      ingredientes: (r.ingredientes || []).map((i) => ({
        alimento_id: i.alimento_id,
        cantidad: i.cantidad,
        unidad: i.unidad || "g",
      })),
    });
    setEditando(true);
    setModal("form");
  };

  const guardar = async (e) => {
    e?.preventDefault?.();
    setGuardando(true);
    try {
      const nombre = form.nombre.trim();
      if (!nombre) throw new Error("Escribe el nombre de la receta.");
      if (!form.ingredientes.length)
        throw new Error("Añade al menos un ingrediente.");
      if (!editando) {
        const repetida = recetas.find((r) => slug(r.nombre) === slug(nombre));
        if (
          repetida &&
          !(await confirmar({
            titulo: "Nombre repetido",
            mensaje: `Ya tienes «${repetida.nombre}». ¿Crear otra receta con el mismo nombre?`,
            accion: "Crear otra",
          }))
        ) {
          return;
        }
      }
      // Sin id, el backend lo genera a partir del nombre.
      const payload = {
        ...(editando ? { id: form.id } : {}),
        nombre,
        rendimiento_porciones: Number(form.rendimiento_porciones) || 1,
        notas: form.notas.trim() || null,
        ingredientes: form.ingredientes.map((i) => ({
          alimento_id: i.alimento_id,
          cantidad: Number(i.cantidad),
          unidad: i.unidad,
        })),
      };
      await call("guardar_receta", payload);
      notify(editando ? "Receta actualizada" : "Receta creada");
      setModal(null);
      await cargar();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const describirReferencia = (ref) =>
    `${ref.fecha} (item #${ref.indice}: ${num(ref.cantidad, 0)} ${ref.unidad})`;

  const eliminar = async (r) => {
    try {
      const refs = (await call("referencias_receta", r.id)) || [];
      const detalle = refs.slice(0, 6).map(describirReferencia);
      if (refs.length > 6) detalle.push(`… y ${refs.length - 6} más.`);
      const ok = await confirmar({
        titulo: "Eliminar receta",
        mensaje: refs.length
          ? `«${r.nombre}» se usa en ${refs.length} registro(s):`
          : `¿Eliminar «${r.nombre}»? Esta acción no se puede deshacer.`,
        detalle,
        aviso: refs.length
          ? "Si la eliminas, esos items quedarán sin poder calcularse."
          : undefined,
        accion: refs.length ? "Eliminar de todos modos" : "Eliminar",
        peligro: true,
      });
      if (!ok) return;
      const res = await call("eliminar_receta", r.id, refs.length > 0);
      if (res && res.eliminado === false) {
        notify("No se eliminó la receta", "error");
        return;
      }
      notify("Receta eliminada");
      await cargar();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const cambiarIngrediente = (idx, campo, valor) => {
    const ingredientes = [...form.ingredientes];
    ingredientes[idx] = { ...ingredientes[idx], [campo]: valor };
    if (campo === "alimento_id") {
      const a = porId.get(valor);
      if (a) ingredientes[idx].unidad = a.unidad_base || "g";
    }
    setForm({ ...form, ingredientes });
  };

  // Totales de la receta. Si falta un ingrediente o una unidad compatible,
  // el total es parcial: no se muestra un número que parezca completo.
  const resumenReceta = (r) => {
    const tot = { kcal: 0, proteina: 0, carbo: 0, grasa: 0 };
    let parcial = false;
    const extras = Object.fromEntries(
      NUTRIENTES_EXTRA.map((n) => [n.campo, { minimo: null, faltan: 0 }]),
    );
    const filas = (r.ingredientes || []).map((ing) => {
      const a = porId.get(ing.alimento_id);
      const base = a ? cantidadEnBase(ing, a) : null;
      const k = a && base !== null && a.kcal_por_100 != null ? (a.kcal_por_100 * base) / 100 : null;
      NUTRIENTES_EXTRA.forEach((n) => {
        const e = extras[n.campo];
        if (a && base !== null && conocido(a[n.por100])) {
          e.minimo = (e.minimo ?? 0) + (a[n.por100] * base) / 100 / (r.rendimiento_porciones || 1);
        } else e.faltan += 1;
      });
      if (k === null) parcial = true;
      else {
        tot.kcal += k;
        tot.proteina += ((a.proteina_g_por_100 ?? 0) * base) / 100;
        tot.carbo += ((a.carbo_g_por_100 ?? 0) * base) / 100;
        tot.grasa += ((a.grasa_g_por_100 ?? 0) * base) / 100;
      }
      return { ...ing, nombre: a?.nombre || `${ing.alimento_id} (no disponible)`, kcal: k };
    });
    const porciones = r.rendimiento_porciones || 1;
    const dividir = (v) => (parcial ? null : v / porciones);
    return {
      filas,
      parcial,
      extras, // por porción
      kcalTotal: parcial ? null : tot.kcal,
      porPorcion: dividir(tot.kcal),
      proteina: dividir(tot.proteina),
      carbo: dividir(tot.carbo),
      grasa: dividir(tot.grasa),
    };
  };

  const actual = recetas.find((x) => x.id === elegida) || recetas[0] || null;

  const registrarPorcion = async (receta) => {
    setRegistrando(true);
    try {
      await call("agregar_receta", receta.id, 1, null, diaHoy || hoyISO());
      notify(`1 porción de «${receta.nombre}» registrada`);
      onRefresh?.();
    } catch (e) {
      notify(e.message, "error");
    } finally {
      setRegistrando(false);
    }
  };

  return (
    <div className="space-y-4">
      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}

      {recetas.length === 0 && !cargando ? (
        <div className="card">
          <Empty icon="libro" title="Aún no hay recetas">
            Crea una con tus alimentos o pídele al agente que busque una:
            «busca una receta de ají de gallina y propónmela».
            <div className="mt-4 flex justify-center gap-2">
              <button type="button" className="btn-primary" onClick={abrirNueva}>
                <Icon name="plus" size={16} /> Nueva receta
              </button>
              <button
                type="button"
                className="btn-ghost"
                onClick={() => preguntar?.("Busca una receta saludable con lo que tengo guardado y propónmela")}
              >
                <Icon name="chat" size={16} /> Pedírsela al agente
              </button>
            </div>
          </Empty>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(260px,340px)_1fr]">
          <div className="flex flex-col gap-3">
            <button type="button" className="btn-primary self-start" onClick={abrirNueva}>
              <Icon name="plus" size={17} /> Nueva receta
            </button>
            <ul className="-mx-1 space-y-0.5" aria-label="Recetas">
              {recetas.map((rec) => {
                const calc = resumenReceta(rec);
                const activo = actual?.id === rec.id;
                return (
                  <li key={rec.id}>
                    <button
                      type="button"
                      onClick={() => setElegida(rec.id)}
                      aria-current={activo ? "true" : undefined}
                      className={cx(
                        "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60",
                        activo
                          ? "bg-white shadow-card dark:bg-slate-900 dark:shadow-none"
                          : "hover:bg-slate-200/50 dark:hover:bg-slate-900/60",
                      )}
                    >
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-semibold text-slate-800 dark:text-slate-100">
                          {rec.nombre}
                        </span>
                        <span className="block text-xs text-slate-500 dark:text-slate-400">
                          {rec.origen === "estimacion" ? "Estimada · " : ""}
                          {rec.ingredientes?.length || 0} ingredientes · {num(rec.rendimiento_porciones, 0)} porc.
                        </span>
                      </span>
                      <span className="tabular text-right text-sm font-bold text-slate-700 dark:text-slate-200">
                        {calc.parcial ? "—" : kcal(calc.porPorcion)}
                        <span className="block text-[10px] font-medium text-slate-500 dark:text-slate-400">kcal/porc.</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          {actual ? (
            <FichaReceta
              receta={actual}
              calc={resumenReceta(actual)}
              onEditar={() => abrirEditar(actual)}
              onEliminar={() => eliminar(actual)}
              onRegistrar={() => registrarPorcion(actual)}
              registrando={registrando}
              onPreguntar={(t) => preguntar?.(t)}
            />
          ) : null}
        </div>
      )}

      <Modal
        open={modal === "form"}
        onClose={() => setModal(null)}
        title={editando ? "Editar receta" : "Nueva receta"}
        wide
        footer={
          <>
            <button type="button" className="btn-ghost" onClick={() => setModal(null)}>
              Cancelar
            </button>
            <button type="button" className="btn-primary" onClick={guardar} disabled={guardando}>
              {guardando ? <Spinner /> : <Icon name="check" size={16} />}
              Guardar
            </button>
          </>
        }
      >
        <form className="space-y-4" onSubmit={guardar}>
          <Field label="Nombre">
            <input
              className="input"
              value={form.nombre}
              onChange={(e) => setForm({ ...form, nombre: e.target.value })}
              placeholder="Avena con frutas"
              required
            />
          </Field>

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Rendimiento (porciones)">
              <input
                type="number"
                min="0.1"
                step="0.1"
                className="input"
                value={form.rendimiento_porciones}
                onChange={(e) =>
                  setForm({ ...form, rendimiento_porciones: e.target.value })
                }
              />
            </Field>
            <Field label="Notas">
              <input
                className="input"
                value={form.notas}
                onChange={(e) => setForm({ ...form, notas: e.target.value })}
                placeholder="Preparación, tiempo…"
              />
            </Field>
          </div>

          <div className="rounded-2xl border border-slate-200 p-3 dark:border-slate-700">
            <div className="mb-2 flex items-center justify-between">
              <p className="text-[13px] font-semibold text-slate-600 dark:text-slate-300">
                Ingredientes
              </p>
              <button
                type="button"
                className="text-xs font-semibold text-brand-700 hover:underline dark:text-brand-300"
                onClick={() =>
                  setForm({
                    ...form,
                    ingredientes: [
                      ...form.ingredientes,
                      {
                        alimento_id: alimentos[0]?.id || "",
                        cantidad: 100,
                        unidad: alimentos[0]?.unidad_base || "g",
                      },
                    ],
                  })
                }
              >
                + Añadir ingrediente
              </button>
            </div>

            {form.ingredientes.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Añade los alimentos que componen la receta.
              </p>
            ) : (
              <div className="space-y-2">
                {form.ingredientes.map((ing, i) => (
                  <div key={i} className="flex flex-wrap items-end gap-2">
                    <select
                      className="input min-w-0 flex-1"
                      aria-label={`Alimento del ingrediente ${i + 1}`}
                      value={ing.alimento_id}
                      onChange={(e) =>
                        cambiarIngrediente(i, "alimento_id", e.target.value)
                      }
                    >
                      <option value="">Selecciona…</option>
                      {alimentos.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.nombre}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      min="0.1"
                      step="0.1"
                      className="input w-24"
                      aria-label={`Cantidad del ingrediente ${i + 1}`}
                      value={ing.cantidad}
                      onChange={(e) =>
                        cambiarIngrediente(i, "cantidad", e.target.value)
                      }
                    />
                    <select
                      className="input w-32"
                      aria-label={`Unidad del ingrediente ${i + 1}`}
                      value={ing.unidad}
                      onChange={(e) =>
                        cambiarIngrediente(i, "unidad", e.target.value)
                      }
                    >
                      {UNIDADES.map((u) => (
                        <option key={u.value} value={u.value}>
                          {u.label}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="btn-icon-danger"
                      onClick={() =>
                        setForm({
                          ...form,
                          ingredientes: form.ingredientes.filter(
                            (_, j) => j !== i,
                          ),
                        })
                      }
                      title="Quitar"
                      aria-label={`Quitar el ingrediente ${i + 1}`}
                    >
                      <Icon name="x" size={16} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </form>
      </Modal>
    </div>
  );
}

function FichaReceta({ receta: r, calc, onEditar, onEliminar, onRegistrar, registrando, onPreguntar }) {
  return (
    <article className="card animate-fade-up p-6" key={r.id} aria-labelledby="receta-nombre">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 id="receta-nombre" className="font-display text-2xl font-extrabold text-slate-950 dark:text-white">
            {r.nombre}
          </h2>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Rinde {num(r.rendimiento_porciones, 0)} {r.rendimiento_porciones === 1 ? "porción" : "porciones"}
            {calc.kcalTotal !== null ? ` · ${kcal(calc.kcalTotal)} kcal en total` : ""}
          </p>
        </div>
        <div className="flex gap-1">
          <button type="button" className="btn-primary" onClick={onRegistrar} disabled={registrando}>
            {registrando ? <Spinner /> : <Icon name="plus" size={16} />} Registrar 1 porción
          </button>
          <button type="button" className="btn-ghost" onClick={onEditar}>
            <Icon name="edit" size={16} /> Editar
          </button>
          <button type="button" className="btn-icon-danger h-9 w-9" onClick={onEliminar} aria-label={`Eliminar ${r.nombre}`} title="Eliminar">
            <Icon name="trash" size={17} />
          </button>
        </div>
      </div>

      {calc.parcial ? (
        <p className="mt-5 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-400/[0.07] dark:text-amber-100">
          <Icon name="alerta" size={16} className="mt-0.5 shrink-0" />
          Falta un ingrediente o una unidad compatible: el total no está completo.
        </p>
      ) : (
        <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          {[
            ["Por porción", kcal(calc.porPorcion), "kcal"],
            ["Proteína", num(calc.proteina, 0), "g"],
            ["Carbohidratos", num(calc.carbo, 0), "g"],
            ["Grasa", num(calc.grasa, 0), "g"],
          ].map(([etiqueta, valor, unidad], i) => (
            <div key={etiqueta}>
              <dt className="text-xs text-slate-500 dark:text-slate-400">{etiqueta}</dt>
              <dd className={cx("tabular mt-1 font-display font-extrabold text-slate-950 dark:text-white", i === 0 ? "text-4xl" : "text-2xl")}>
                {valor}
                <span className="ml-1 font-sans text-xs font-semibold text-slate-500 dark:text-slate-400">{unidad}</span>
              </dd>
            </div>
          ))}
        </dl>
      )}

      {NUTRIENTES_EXTRA.some((n) => conocido(calc.extras[n.campo].minimo)) ? (
        <>
          <h3 className="mt-6 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
            Minerales y otros por porción
          </h3>
          <dl className="mt-2 grid gap-x-8 gap-y-1.5 text-sm xl:grid-cols-2">
            {NUTRIENTES_EXTRA.filter((n) => conocido(calc.extras[n.campo].minimo)).map((n) => {
              const e = calc.extras[n.campo];
              return (
                <div key={n.campo} className="flex items-baseline justify-between gap-3">
                  <dt className="text-slate-600 dark:text-slate-300">{n.etiqueta}</dt>
                  <dd className="tabular text-right text-slate-800 dark:text-slate-100">
                    {textoCobertura(e, n.unidad)}
                    {e.faltan ? (
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        {" "}
                        · {e.faltan === 1 ? "falta 1 ingrediente" : `faltan ${e.faltan} ingredientes`}
                      </span>
                    ) : null}
                  </dd>
                </div>
              );
            })}
          </dl>
        </>
      ) : null}

      <h3 className="mt-8 text-[13px] font-semibold text-slate-600 dark:text-slate-300">Ingredientes</h3>
      <table className="mt-2 w-full text-sm">
        <caption className="sr-only">Ingredientes de {r.nombre}</caption>
        <tbody>
          {calc.filas.map((ing, i) => (
            <tr key={i} className="border-t border-slate-100 dark:border-slate-800">
              <th scope="row" className="py-2.5 text-left font-medium text-slate-700 dark:text-slate-200">{ing.nombre}</th>
              <td className="tabular py-2.5 text-right text-slate-500 dark:text-slate-400">
                {num(ing.cantidad, 0)} {ing.unidad}
              </td>
              <td className="tabular w-24 py-2.5 text-right font-semibold text-slate-800 dark:text-slate-100">
                {ing.kcal === null ? "—" : `${kcal(ing.kcal)} kcal`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {r.notas ? (
        <>
          <h3 className="mt-6 text-[13px] font-semibold text-slate-600 dark:text-slate-300">Preparación y notas</h3>
          <p className="mt-1 whitespace-pre-line text-sm leading-relaxed text-slate-600 dark:text-slate-300">{r.notas}</p>
        </>
      ) : null}

      <div className="mt-6 flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-5 dark:border-slate-800">
        <button
          type="button"
          className="btn-quiet"
          onClick={() => onPreguntar(`¿Cómo puedo hacer más saludable mi receta «${r.nombre}»?`)}
        >
          <Icon name="chispa" size={16} /> Mejorarla con el agente
        </button>
      </div>
    </article>
  );
}
