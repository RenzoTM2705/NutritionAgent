import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { UNIDADES, kcal, num, slug } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Field,
  Icon,
  Modal,
  Pill,
  SectionHeader,
  Spinner,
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

export default function Recetas({ refreshKey, notify }) {
  const [recetas, setRecetas] = useState([]);
  const [alimentos, setAlimentos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [modal, setModal] = useState(null);
  const [editando, setEditando] = useState(false);
  const [form, setForm] = useState(VACIA);
  const [guardando, setGuardando] = useState(false);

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
      if (!form.id.trim()) throw new Error("El id es obligatorio.");
      if (!form.nombre.trim()) throw new Error("El nombre es obligatorio.");
      if (!form.ingredientes.length)
        throw new Error("Añade al menos un ingrediente.");
      const payload = {
        id: form.id.trim(),
        nombre: form.nombre.trim(),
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
      let mensaje = `¿Eliminar la receta "${r.nombre}"?`;
      if (refs.length) {
        const muestra = refs.slice(0, 6).map(describirReferencia).join("\n");
        const resto =
          refs.length > 6 ? `\n… y ${refs.length - 6} más.` : "";
        mensaje =
          `La receta "${r.nombre}" se usa en ${refs.length} registro(s):\n` +
          `${muestra}${resto}\n\n` +
          "Si la eliminas, esos items quedarán sin poder calcularse. " +
          "¿Eliminar de todos modos?";
      }
      if (!window.confirm(mensaje)) return;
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

  const resumenReceta = (r) => {
    let kcalTotal = 0;
    let desconocido = false;
    for (const ing of r.ingredientes || []) {
      const a = porId.get(ing.alimento_id);
      if (!a || a.kcal_por_100 === null || a.kcal_por_100 === undefined) {
        desconocido = true;
        continue;
      }
      const base = cantidadEnBase(ing, a);
      if (base === null) {
        desconocido = true;
        continue;
      }
      kcalTotal += (a.kcal_por_100 * base) / 100;
    }
    // Si falta un ingrediente o una unidad compatible, el total es parcial:
    // no se muestra un número que parezca completo.
    if (desconocido) return { kcalTotal: null, porPorcion: null, parcial: true };
    const porciones = r.rendimiento_porciones || 1;
    return {
      kcalTotal,
      porPorcion: kcalTotal / porciones,
      parcial: false,
    };
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Recetas"
        subtitle="Combina alimentos y registra la receta completa con un solo item."
        actions={
          <button className="btn-primary" onClick={abrirNueva}>
            <Icon name="plus" size={17} /> Nueva receta
          </button>
        }
      />

      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}

      {recetas.length === 0 && !cargando ? (
        <div className="card">
          <Empty icon="recetas" title="Aún no hay recetas">
            Crea una receta con sus ingredientes para reutilizarla.
          </Empty>
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {recetas.map((r) => {
            const calc = resumenReceta(r);
            return (
              <div key={r.id} className="card flex flex-col p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-bold text-slate-800 dark:text-white">
                      {r.nombre}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {r.ingredientes?.length || 0} ingredientes ·{" "}
                      {num(r.rendimiento_porciones, 0)} porciones
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <button
                      type="button"
                      className="btn-icon"
                      onClick={() => abrirEditar(r)}
                      title="Editar"
                      aria-label={`Editar receta ${r.nombre}`}
                    >
                      <Icon name="edit" size={16} />
                    </button>
                    <button
                      type="button"
                      className="btn-icon-danger"
                      onClick={() => eliminar(r)}
                      title="Eliminar"
                      aria-label={`Eliminar receta ${r.nombre}`}
                    >
                      <Icon name="trash" size={16} />
                    </button>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap gap-2">
                  {calc.parcial ? (
                    <Pill
                      tone="amber"
                      title="Falta un ingrediente o una unidad compatible; el total no está completo."
                    >
                      Cálculo parcial
                    </Pill>
                  ) : (
                    <>
                      <Pill tone="brand">{kcal(calc.porPorcion)} kcal / porción</Pill>
                      <Pill tone="slate">{kcal(calc.kcalTotal)} kcal total</Pill>
                    </>
                  )}
                </div>

                <ul className="mt-3 space-y-1 border-t border-slate-100 pt-2 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-300">
                  {(r.ingredientes || []).map((ing, i) => (
                    <li key={i} className="flex justify-between gap-2">
                      <span className="truncate">
                        {porId.get(ing.alimento_id)?.nombre ||
                          `${ing.alimento_id} (no disponible)`}
                      </span>
                      <span className="shrink-0 tabular-nums text-slate-500 dark:text-slate-400">
                        {num(ing.cantidad, 0)} {ing.unidad}
                      </span>
                    </li>
                  ))}
                </ul>

                {r.notas ? (
                  <p className="mt-2 text-xs italic text-slate-500 dark:text-slate-400">
                    {r.notas}
                  </p>
                ) : null}
              </div>
            );
          })}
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
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="ID" hint="Se usa para registrar la receta en el chat.">
              <input
                className="input"
                value={form.id}
                onChange={(e) => setForm({ ...form, id: e.target.value })}
                onBlur={() => {
                  if (!editando && !form.id && form.nombre)
                    setForm({ ...form, id: slug(form.nombre) });
                }}
                disabled={editando}
                placeholder="avena-con-frutas"
                required
              />
            </Field>
            <Field label="Nombre">
              <input
                className="input"
                value={form.nombre}
                onChange={(e) => {
                  const nombre = e.target.value;
                  setForm({
                    ...form,
                    nombre,
                    id: editando || form.id ? form.id : slug(nombre),
                  });
                }}
                required
              />
            </Field>
          </div>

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
              <p className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">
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
