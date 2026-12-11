import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { UNIDADES_BASE, cx, kcal, num, slug } from "../utils.js";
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

const COLS = {
  nombre: { label: "Nombre", cls: "font-medium" },
  marca: { label: "Marca" },
  unidad_base: { label: "Unidad" },
  kcal_por_100: { label: "Kcal/100", fmt: (v) => kcal(v), right: true },
  proteina_g_por_100: { label: "Prot.", fmt: (v) => num(v), right: true },
  grasa_g_por_100: { label: "Grasa", fmt: (v) => num(v), right: true },
  carbo_g_por_100: { label: "Carbo.", fmt: (v) => num(v), right: true },
  peso_referencia_g: { label: "Peso ref.", fmt: (v) => num(v), right: true },
  fuente: { label: "Fuente" },
  notas: { label: "Notas" },
};

const VACIO = {
  id: "",
  nombre: "",
  marca: "",
  unidad_base: "g",
  peso_referencia_g: "",
  kcal_por_100: "",
  proteina_g_por_100: "",
  grasa_g_por_100: "",
  carbo_g_por_100: "",
  fuente: "",
  notas: "",
  extras: [],
};

function numOrNull(v) {
  if (v === "" || v === null || v === undefined) return null;
  const n = Number(String(v).replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

function valorExtra(texto) {
  const t = String(texto).trim();
  if (t === "") return "";
  if (/^-?\d+(?:[.,]\d+)?$/.test(t)) return Number(t.replace(",", "."));
  if (t.toLowerCase() === "true") return true;
  if (t.toLowerCase() === "false") return false;
  return t;
}

export default function Alimentos({ refreshKey, notify }) {
  const [alimentos, setAlimentos] = useState([]);
  const [columnas, setColumnas] = useState(null);
  const [busqueda, setBusqueda] = useState("");
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [modal, setModal] = useState(null); // 'form' | 'columnas'
  const [editando, setEditando] = useState(false);
  const [form, setForm] = useState(VACIO);
  const [seleccion, setSeleccion] = useState([]);
  const [guardando, setGuardando] = useState(false);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError("");
    try {
      const [lista, cols] = await Promise.all([
        call("alimentos"),
        call("columnas_alimentos"),
      ]);
      setAlimentos(lista || []);
      setColumnas(cols);
      setSeleccion(cols.seleccionadas || []);
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar, refreshKey]);

  const filtrados = useMemo(() => {
    const q = busqueda.trim().toLowerCase();
    if (!q) return alimentos;
    return alimentos.filter((a) => {
      const texto = [
        a.id,
        a.nombre,
        a.marca,
        a.fuente,
        a.notas,
        ...Object.values(a.extras || {}),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return texto.includes(q);
    });
  }, [alimentos, busqueda]);

  const extrasDisponibles = columnas?.extras || [];
  const columnasVisibles = seleccion.filter(
    (c) => COLS[c] || extrasDisponibles.includes(c),
  );

  const abrirNuevo = () => {
    setForm({ ...VACIO });
    setEditando(false);
    setModal("form");
  };

  const abrirEditar = (a) => {
    setForm({
      id: a.id,
      nombre: a.nombre || "",
      marca: a.marca || "",
      unidad_base: a.unidad_base || "g",
      peso_referencia_g: a.peso_referencia_g ?? "",
      kcal_por_100: a.kcal_por_100 ?? "",
      proteina_g_por_100: a.proteina_g_por_100 ?? "",
      grasa_g_por_100: a.grasa_g_por_100 ?? "",
      carbo_g_por_100: a.carbo_g_por_100 ?? "",
      fuente: a.fuente || "",
      notas: a.notas || "",
      extras: Object.entries(a.extras || {}).map(([clave, valor]) => ({
        clave,
        valor: String(valor),
      })),
    });
    setEditando(true);
    setModal("form");
  };

  const guardar = async (e) => {
    e?.preventDefault?.();
    setGuardando(true);
    try {
      const extras = {};
      for (const { clave, valor } of form.extras) {
        if (clave.trim()) extras[clave.trim()] = valorExtra(valor);
      }
      const payload = {
        id: form.id.trim(),
        nombre: form.nombre.trim(),
        marca: form.marca.trim() || null,
        unidad_base: form.unidad_base,
        peso_referencia_g: numOrNull(form.peso_referencia_g),
        kcal_por_100: numOrNull(form.kcal_por_100),
        proteina_g_por_100: numOrNull(form.proteina_g_por_100),
        grasa_g_por_100: numOrNull(form.grasa_g_por_100),
        carbo_g_por_100: numOrNull(form.carbo_g_por_100),
        fuente: form.fuente.trim() || null,
        notas: form.notas.trim() || null,
        extras,
      };
      if (!payload.id) throw new Error("El id es obligatorio.");
      if (!payload.nombre) throw new Error("El nombre es obligatorio.");
      await call("guardar_alimento", payload);
      notify(editando ? "Alimento actualizado" : "Alimento creado");
      setModal(null);
      await cargar();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const describirReferencia = (r) => {
    const detalle = `${num(r.cantidad, 0)} ${r.unidad}`;
    if (r.tipo === "receta") {
      return `receta "${r.nombre}" (ingrediente #${r.indice}: ${detalle})`;
    }
    return `${r.fecha} (item #${r.indice}: ${detalle})`;
  };

  const eliminar = async (a) => {
    try {
      const refs = (await call("referencias_alimento", a.id)) || [];
      let mensaje = `¿Eliminar el alimento "${a.nombre}"?`;
      if (refs.length) {
        const muestra = refs.slice(0, 6).map(describirReferencia).join("\n");
        const resto =
          refs.length > 6 ? `\n… y ${refs.length - 6} más.` : "";
        mensaje =
          `El alimento "${a.nombre}" se usa en ${refs.length} lugar(es):\n` +
          `${muestra}${resto}\n\n` +
          "Si lo eliminas, esos items quedarán sin poder calcularse. " +
          "¿Eliminar de todos modos?";
      }
      if (!window.confirm(mensaje)) return;
      const res = await call("eliminar_alimento", a.id, refs.length > 0);
      if (res && res.eliminado === false) {
        notify("No se eliminó el alimento", "error");
        return;
      }
      notify("Alimento eliminado");
      await cargar();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const guardarColumnas = async () => {
    if (!seleccion.length) {
      notify("Elige al menos una columna.", "error");
      return;
    }
    try {
      const actuales = await call("ajustes");
      actuales.columnas_alimentos = seleccion;
      await call("guardar_ajustes", actuales);
      setColumnas({ ...columnas, seleccionadas: seleccion });
      setModal(null);
      notify("Columnas guardadas");
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const alternarColumna = (c) =>
    setSeleccion((s) => (s.includes(c) ? s.filter((x) => x !== c) : [...s, c]));

  const celda = (a, col) => {
    if (COLS[col]) {
      const cfg = COLS[col];
      const valor = a[col];
      if (valor === null || valor === undefined || valor === "") return "—";
      return cfg.fmt ? cfg.fmt(valor) : valor;
    }
    const v = a.extras?.[col];
    return v === undefined || v === null || v === "" ? "—" : String(v);
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Alimentos"
        subtitle={`${alimentos.length} alimentos en tu bóveda. Elige qué columnas ver.`}
        actions={
          <>
            <button type="button" className="btn-ghost" onClick={() => setModal("columnas")}>
              <Icon name="columnas" size={16} /> Columnas
            </button>
            <button type="button" className="btn-primary" onClick={abrirNuevo}>
              <Icon name="plus" size={17} /> Nuevo alimento
            </button>
          </>
        }
      />

      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}

      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3 dark:border-slate-800">
          <div className="relative w-full max-w-sm">
            <Icon
              name="search"
              size={16}
              className="pointer-events-none absolute left-3 top-2.5 text-slate-400"
            />
            <input
              className="input pl-9"
              placeholder="Buscar por nombre, marca, extra…"
              aria-label="Buscar alimentos"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
            />
          </div>
          {cargando ? <Spinner className="text-brand-500" /> : null}
        </div>

        {filtrados.length === 0 && !cargando ? (
          <Empty icon="alimentos" title="No hay alimentos que coincidan">
            Crea uno nuevo o cambia la búsqueda.
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-sm">
              <caption className="sr-only">
                Alimentos guardados en la bóveda con sus valores por 100 g o
                100 ml.
              </caption>
              <thead>
                <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  {columnasVisibles.map((c) => (
                    <th
                      key={c}
                      scope="col"
                      className={cx(
                        "whitespace-nowrap px-3 py-2 font-semibold xl:px-4",
                        COLS[c]?.right ? "text-right" : "text-left",
                      )}
                    >
                      {COLS[c]?.label || c}
                    </th>
                  ))}
                  <th scope="col" className="px-3 py-2 xl:px-4">
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {filtrados.map((a) => (
                  <tr
                    key={a.id}
                    className="border-b border-slate-50 last:border-0 hover:bg-slate-50/70 dark:border-slate-800/60 dark:hover:bg-slate-800/40"
                  >
                    {columnasVisibles.map((c) => (
                      <td
                        key={c}
                        className={cx(
                          "whitespace-nowrap px-3 py-2.5 xl:px-4",
                          COLS[c]?.right
                            ? "text-right tabular-nums text-slate-600 dark:text-slate-300"
                            : "text-left text-slate-600 dark:text-slate-300",
                          c === "nombre" &&
                            "font-medium text-slate-800 dark:text-slate-100",
                          c === "notas" && "max-w-[16rem] truncate",
                        )}
                        title={String(celda(a, c))}
                      >
                        {celda(a, c)}
                      </td>
                    ))}
                    <td className="px-3 py-2.5 xl:px-4">
                      <div className="flex justify-end gap-1">
                        <button
                          type="button"
                          className="btn-icon"
                          onClick={() => abrirEditar(a)}
                          title="Editar"
                          aria-label={`Editar ${a.nombre}`}
                        >
                          <Icon name="edit" size={16} />
                        </button>
                        <button
                          type="button"
                          className="btn-icon-danger"
                          onClick={() => eliminar(a)}
                          title="Eliminar"
                          aria-label={`Eliminar ${a.nombre}`}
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
        open={modal === "form"}
        onClose={() => setModal(null)}
        title={editando ? "Editar alimento" : "Nuevo alimento"}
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
            <Field
              label="ID"
              hint="Sin espacios. Se usa en la bóveda y en el chat."
            >
              <input
                className="input"
                value={form.id}
                onChange={(e) => setForm({ ...form, id: e.target.value })}
                onBlur={() => {
                  if (!editando && !form.id && form.nombre) {
                    setForm({ ...form, id: slug(form.nombre) });
                  }
                }}
                placeholder="arroz-blanco"
                disabled={editando}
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
                placeholder="Arroz blanco cocido"
                required
              />
            </Field>
            <Field label="Marca">
              <input
                className="input"
                value={form.marca}
                onChange={(e) => setForm({ ...form, marca: e.target.value })}
              />
            </Field>
            <Field
              label="Unidad base"
              hint="Los valores se guardan por 100 g o 100 ml."
            >
              <select
                className="input"
                value={form.unidad_base}
                onChange={(e) => setForm({ ...form, unidad_base: e.target.value })}
              >
                {UNIDADES_BASE.map((u) => (
                  <option key={u.value} value={u.value}>
                    {u.label}
                  </option>
                ))}
              </select>
            </Field>
          </div>

          <div className="rounded-2xl border border-slate-200 p-3 dark:border-slate-700">
            <p className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Valores por 100 {form.unidad_base === "ml" ? "ml" : "g"}
            </p>
            <div className="grid gap-3 sm:grid-cols-4">
              <Field label="Kcal">
                <input
                  type="number"
                  min="0"
                  step="0.1"
                  className="input"
                  value={form.kcal_por_100}
                  onChange={(e) => setForm({ ...form, kcal_por_100: e.target.value })}
                />
              </Field>
              <Field label="Proteína (g)">
                <input
                  type="number"
                  min="0"
                  step="0.1"
                  className="input"
                  value={form.proteina_g_por_100}
                  onChange={(e) =>
                    setForm({ ...form, proteina_g_por_100: e.target.value })
                  }
                />
              </Field>
              <Field label="Grasa (g)">
                <input
                  type="number"
                  min="0"
                  step="0.1"
                  className="input"
                  value={form.grasa_g_por_100}
                  onChange={(e) =>
                    setForm({ ...form, grasa_g_por_100: e.target.value })
                  }
                />
              </Field>
              <Field label="Carbohidratos (g)">
                <input
                  type="number"
                  min="0"
                  step="0.1"
                  className="input"
                  value={form.carbo_g_por_100}
                  onChange={(e) =>
                    setForm({ ...form, carbo_g_por_100: e.target.value })
                  }
                />
              </Field>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Peso de referencia (g)" hint="Opcional. Sirve para 'porción'.">
              <input
                type="number"
                min="0"
                step="0.1"
                className="input"
                value={form.peso_referencia_g}
                onChange={(e) =>
                  setForm({ ...form, peso_referencia_g: e.target.value })
                }
              />
            </Field>
            <Field label="Fuente">
              <input
                className="input"
                value={form.fuente}
                onChange={(e) => setForm({ ...form, fuente: e.target.value })}
                placeholder="USDA, etiqueta, estimación…"
              />
            </Field>
          </div>

          <Field label="Notas">
            <textarea
              className="input min-h-[70px] resize-y"
              value={form.notas}
              onChange={(e) => setForm({ ...form, notas: e.target.value })}
              placeholder="Alérgenos, preparación, observaciones…"
            />
          </Field>

          <div className="rounded-2xl border border-slate-200 p-3 dark:border-slate-700">
            <div className="mb-2 flex items-center justify-between">
              <p className="text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                Datos extra (opcionales)
              </p>
              <button
                type="button"
                className="text-xs font-semibold text-brand-700 hover:underline dark:text-brand-300"
                onClick={() =>
                  setForm({
                    ...form,
                    extras: [...form.extras, { clave: "", valor: "" }],
                  })
                }
              >
                + Añadir campo
              </button>
            </div>
            {form.extras.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Código de barras, precio, tienda, alérgenos… lo que necesites.
              </p>
            ) : (
              <div className="space-y-2">
                {form.extras.map((extra, i) => (
                  <div key={i} className="flex gap-2">
                    <input
                      className="input"
                      placeholder="clave"
                      aria-label={`Clave del campo extra ${i + 1}`}
                      value={extra.clave}
                      onChange={(e) => {
                        const extras = [...form.extras];
                        extras[i] = { ...extra, clave: e.target.value };
                        setForm({ ...form, extras });
                      }}
                    />
                    <input
                      className="input"
                      placeholder="valor"
                      aria-label={`Valor del campo extra ${i + 1}`}
                      value={extra.valor}
                      onChange={(e) => {
                        const extras = [...form.extras];
                        extras[i] = { ...extra, valor: e.target.value };
                        setForm({ ...form, extras });
                      }}
                    />
                    <button
                      type="button"
                      className="btn-icon-danger"
                      onClick={() =>
                        setForm({
                          ...form,
                          extras: form.extras.filter((_, j) => j !== i),
                        })
                      }
                      title="Quitar"
                      aria-label={`Quitar el campo extra ${i + 1}`}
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

      <Modal
        open={modal === "columnas"}
        onClose={() => setModal(null)}
        title="Columnas visibles"
        footer={
          <>
            <button type="button" className="btn-ghost" onClick={() => setModal(null)}>
              Cancelar
            </button>
            <button type="button" className="btn-primary" onClick={guardarColumnas}>
              <Icon name="check" size={16} /> Guardar
            </button>
          </>
        }
      >
        <div className="space-y-4">
          <div>
            <p className="label">Campos del alimento</p>
            <div className="grid grid-cols-2 gap-2">
              {Object.entries(COLS).map(([clave, cfg]) => (
                <label
                  key={clave}
                  className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-slate-50 dark:hover:bg-slate-800"
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-brand-600"
                    checked={seleccion.includes(clave)}
                    onChange={() => alternarColumna(clave)}
                  />
                  {cfg.label}
                </label>
              ))}
            </div>
          </div>
          {extrasDisponibles.length > 0 ? (
            <div>
              <p className="label">Datos extra detectados</p>
              <div className="grid grid-cols-2 gap-2">
                {extrasDisponibles.map((clave) => (
                  <label
                    key={clave}
                    className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-slate-50 dark:hover:bg-slate-800"
                  >
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-brand-600"
                      checked={seleccion.includes(clave)}
                      onChange={() => alternarColumna(clave)}
                    />
                    {clave}
                  </label>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
