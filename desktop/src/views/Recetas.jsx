import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import Reglas, { useReglas } from "../components/Reglas.jsx";
import ImportarReceta from "../components/ImportarReceta.jsx";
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
  pasos: "",
  sin_contar: [],
  al_gusto: [],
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

export default function Recetas({ refreshKey, notify, onRefresh, preguntar, diaHoy, proveedor, importarPedido, onImportarAbierto }) {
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

  // Llegar desde el chat con «Importar una receta» abre directamente la ventana.
  useEffect(() => {
    if (!importarPedido) return;
    setModal("importar");
    onImportarAbierto?.();
  }, [importarPedido, onImportarAbierto]);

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
      pasos: (r.pasos || []).join("\n"),
      sin_contar: r.sin_contar || [],
      al_gusto: r.al_gusto || [],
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
        pasos: form.pasos.split("\n").map((p) => p.trim()).filter(Boolean),
        sin_contar: form.sin_contar,
        al_gusto: form.al_gusto,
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
    const sinContar = r.sin_contar || [];
    const alGusto = r.al_gusto || [];
    let parcial = sinContar.length > 0;
    const extras = Object.fromEntries(
      NUTRIENTES_EXTRA.map((n) => [n.campo, { minimo: null, faltan: sinContar.length + alGusto.length }]),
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
      sinContar,
      alGusto,
      alMenos: parcial && tot.kcal > 0 ? tot.kcal / porciones : null,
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
            Importa una que ya tengas, créala con tus alimentos o pídele al agente que busque una:
            «busca una receta de ají de gallina y propónmela».
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              <button type="button" className="btn-primary" onClick={() => setModal("importar")}>
                <Icon name="libro" size={16} /> Importar receta
              </button>
              <button type="button" className="btn-ghost" onClick={abrirNueva}>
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
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-primary" onClick={abrirNueva}>
                <Icon name="plus" size={17} /> Nueva receta
              </button>
              <button type="button" className="btn-ghost" onClick={() => setModal("importar")}>
                Importar receta
              </button>
            </div>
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
                        {!calc.parcial ? kcal(calc.porPorcion) : calc.alMenos === null ? "—" : kcal(calc.alMenos)}
                        <span className="block text-[10px] font-medium text-slate-500 dark:text-slate-400">
                          {calc.alMenos === null ? "" : "o más "}kcal/porc.
                        </span>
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

      <ImportarReceta
        open={modal === "importar"}
        onClose={() => setModal(null)}
        proveedor={proveedor}
        notify={notify}
        onGuardada={async (receta) => {
          setModal(null);
          notify(`Receta «${receta.nombre}» guardada`);
          await cargar();
          setElegida(receta.id);
        }}
      />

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
                placeholder="Tiempo, trucos…"
              />
            </Field>
          </div>

          <Field label="Preparación (un paso por línea)">
            <textarea
              className="input min-h-24"
              value={form.pasos}
              onChange={(e) => setForm({ ...form, pasos: e.target.value })}
            />
          </Field>

          {form.sin_contar.length || form.al_gusto.length ? (
            <div className="text-sm text-slate-600 dark:text-slate-300">
              <p>Sin contar en el cálculo. Quita los que ya hayas añadido como ingredientes:</p>
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {["sin_contar", "al_gusto"].flatMap((campo) =>
                  form[campo].map((n, i) => (
                    <li key={`${campo}-${i}`}>
                      <button
                        type="button"
                        className="btn-quiet !py-1"
                        onClick={() => setForm({ ...form, [campo]: form[campo].filter((_, j) => j !== i) })}
                        aria-label={`Quitar ${n} de lo que falta`}
                      >
                        {n} <Icon name="x" size={13} />
                      </button>
                    </li>
                  )),
                )}
              </ul>
            </div>
          ) : null}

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
  const reglas = useReglas("reglas_receta", [r.id], JSON.stringify(r));
  const cambios = useReglas("cambios_receta", [r.id], JSON.stringify(r));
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
          <span>
            {calc.alMenos === null ? "" : `Al menos ${kcal(calc.alMenos)} kcal por porción. `}
            {calc.sinContar.length
              ? `El total no está completo. Sin contar: ${calc.sinContar.join(", ")}.`
              : "Falta un ingrediente o una unidad compatible: el total no está completo."}
          </span>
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

      <Reglas reglas={reglas} titulo="Una porción con tus límites" className="mt-6" />
      {cambios.map((c) => (
        <section key={c.regla} className="surface mt-3 p-4 text-sm" aria-label={`Cómo bajar ${c.titulo.toLowerCase()}`}>
          <p className="text-slate-700 dark:text-slate-200">
            <span className="font-semibold text-slate-900 dark:text-white">{c.titulo}.</span> {c.motivo}
          </p>
          {c.cambios.length ? (
            <ul className="mt-2.5 space-y-2">
              {c.cambios.map((x) => (
                <li key={x.texto} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
                  <span className="min-w-0 flex-1 basis-56 text-slate-600 dark:text-slate-300">{x.texto}</span>
                  <span className="tabular text-xs font-semibold text-slate-900 dark:text-white">
                    {x.antes} → {x.despues}
                    <span className="ml-1.5 font-medium text-slate-500 dark:text-slate-400">
                      {{ cumple: "dentro del límite", cerca: "aún alto", supera: "aún supera", sin_datos: "faltan datos" }[x.estado]}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ))}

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
          {[...calc.sinContar, ...calc.alGusto].map((n, i) => (
            <tr key={`falta-${i}`} className="border-t border-slate-100 dark:border-slate-800">
              <th scope="row" className="py-2.5 text-left font-medium text-slate-700 dark:text-slate-200">{n}</th>
              <td colSpan={2} className="py-2.5 text-right text-xs text-slate-500 dark:text-slate-400">
                {i < calc.sinContar.length ? "sin contar" : "al gusto, sin contar"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {r.pasos?.length ? (
        <>
          <h3 className="mt-6 text-[13px] font-semibold text-slate-600 dark:text-slate-300">Preparación</h3>
          <ol className="mt-1 list-decimal space-y-1.5 pl-5 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
            {r.pasos.map((p, i) => (
              <li key={i}>{p}</li>
            ))}
          </ol>
        </>
      ) : null}

      {r.url ? (
        <p className="mt-4 truncate text-sm">
          <a href={r.url} target="_blank" rel="noreferrer" className="font-medium text-brand-700 hover:underline dark:text-brand-300">
            Ver la receta original
          </a>
        </p>
      ) : null}

      {r.notas ? (
        <>
          <h3 className="mt-6 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
            {r.pasos?.length ? "Notas" : "Preparación y notas"}
          </h3>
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
