import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import { UNIDADES_BASE, cx, kcal, num, slug } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Field,
  Icon,
  ListaCandidatos,
  Modal,
  PieBusqueda,
  SectionHeader,
  Spinner,
  useConfirmar,
} from "../ui.jsx";

// Marca, fuente y datos extra ya no se piden ni se muestran: si un alimento
// antiguo los tiene, el backend los conserva al editar.
const COLS = {
  nombre: { label: "Nombre", cls: "font-medium" },
  unidad_base: { label: "Unidad" },
  kcal_por_100: { label: "Kcal/100", fmt: (v) => kcal(v), right: true },
  proteina_g_por_100: { label: "Prot.", fmt: (v) => num(v), right: true },
  grasa_g_por_100: { label: "Grasa", fmt: (v) => num(v), right: true },
  carbo_g_por_100: { label: "Carbo.", fmt: (v) => num(v), right: true },
  peso_referencia_g: { label: "Peso/unidad", fmt: (v) => num(v), right: true },
  notas: { label: "Notas" },
};

const VACIO = {
  id: "",
  nombre: "",
  unidad_base: "g",
  cantidad: 100,
  kcal: "",
  proteina: "",
  grasa: "",
  carbo: "",
  peso_unidad: "",
  notas: "",
};

const NUTRIENTES = [
  { campo: "kcal", label: "Kcal" },
  { campo: "proteina", label: "Proteína (g)" },
  { campo: "grasa", label: "Grasa (g)" },
  { campo: "carbo", label: "Carbohidratos (g)" },
];

function numOrNull(v) {
  if (v === "" || v === null || v === undefined) return null;
  const n = Number(String(v).replace(",", "."));
  return Number.isFinite(n) ? n : null;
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
  const confirmar = useConfirmar();
  const [internet, setInternet] = useState({
    abierta: false,
    cargando: false,
    cargandoWeb: false,
    error: "",
    resultado: null,
  });

  // web=true amplía a la web; USDA y Open Food Facts se reutilizan (caché).
  const buscarEnInternet = async (web = false) => {
    const consulta = form.nombre.trim();
    if (!consulta) return;
    setInternet((b) =>
      web
        ? { ...b, cargandoWeb: true }
        : { abierta: true, cargando: true, cargandoWeb: false, error: "", resultado: null },
    );
    try {
      const resultado = await call("buscar_alimento_internet", consulta, web);
      setInternet({ abierta: true, cargando: false, cargandoWeb: false, error: "", resultado });
    } catch (e) {
      if (web) {
        setInternet((b) => ({ ...b, cargandoWeb: false }));
        notify(e.message, "error");
      } else {
        setInternet({ abierta: true, cargando: false, cargandoWeb: false, error: e.message, resultado: null });
      }
    }
  };

  // Rellena el formulario con la opción elegida; el usuario aún revisa y guarda.
  const usarCandidato = (c) => {
    setForm((f) => ({
      ...f,
      nombre: c.nombre_es || c.nombre,
      unidad_base: c.unidad_base === "ml" ? "ml" : "g",
      cantidad: 100,
      kcal: c.kcal_por_100 ?? "",
      proteina: c.proteina_g_por_100 ?? "",
      grasa: c.grasa_g_por_100 ?? "",
      carbo: c.carbo_g_por_100 ?? "",
      notas: f.notas.trim() ? `${f.notas.trim()}\n${c.notas}` : c.notas,
    }));
    setInternet((b) => ({ ...b, abierta: false }));
    notify("Valores copiados. Revísalos y pulsa Guardar.", "info");
  };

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

  const columnasVisibles = seleccion.filter((c) => COLS[c]);

  const abrirNuevo = () => {
    setForm({ ...VACIO });
    setEditando(false);
    setModal("form");
  };

  // Al editar se muestran los valores guardados (por 100); el usuario puede
  // cambiar la cantidad si prefiere copiar los de una etiqueta.
  const abrirEditar = (a) => {
    setForm({
      id: a.id,
      nombre: a.nombre || "",
      unidad_base: a.unidad_base || "g",
      cantidad: 100,
      kcal: a.kcal_por_100 ?? "",
      proteina: a.proteina_g_por_100 ?? "",
      grasa: a.grasa_g_por_100 ?? "",
      carbo: a.carbo_g_por_100 ?? "",
      peso_unidad: a.peso_referencia_g ?? "",
      notas: a.notas || "",
    });
    setEditando(true);
    setModal("form");
  };

  const guardar = async (e) => {
    e?.preventDefault?.();
    setGuardando(true);
    try {
      const nombre = form.nombre.trim();
      if (!nombre) throw new Error("Escribe el nombre del alimento.");
      const cantidad = numOrNull(form.cantidad);
      if (!cantidad || cantidad <= 0)
        throw new Error("La cantidad debe ser mayor que 0.");
      if (!editando) {
        const repetido = alimentos.find((a) => slug(a.nombre) === slug(nombre));
        if (
          repetido &&
          !(await confirmar({
            titulo: "Nombre repetido",
            mensaje: `Ya tienes «${repetido.nombre}». ¿Crear otro alimento con el mismo nombre?`,
            accion: "Crear otro",
          }))
        ) {
          return;
        }
      }
      // El backend convierte a 100 g/ml con cantidad_referencia y genera el
      // id si es nuevo; marca, fuente y extras antiguos se conservan.
      const payload = {
        nombre,
        unidad_base: form.unidad_base,
        cantidad_referencia: cantidad,
        kcal_por_100: numOrNull(form.kcal),
        proteina_g_por_100: numOrNull(form.proteina),
        grasa_g_por_100: numOrNull(form.grasa),
        carbo_g_por_100: numOrNull(form.carbo),
        peso_referencia_g: numOrNull(form.peso_unidad),
        notas: form.notas.trim() || null,
      };
      if (editando) payload.id = form.id;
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
      const detalle = refs.slice(0, 6).map(describirReferencia);
      if (refs.length > 6) detalle.push(`… y ${refs.length - 6} más.`);
      const ok = await confirmar({
        titulo: "Eliminar alimento",
        mensaje: refs.length
          ? `«${a.nombre}» se usa en ${refs.length} lugar(es):`
          : `¿Eliminar «${a.nombre}»? Esta acción no se puede deshacer.`,
        detalle,
        aviso: refs.length
          ? "Si lo eliminas, esos items quedarán sin poder calcularse."
          : undefined,
        accion: refs.length ? "Eliminar de todos modos" : "Eliminar",
        peligro: true,
      });
      if (!ok) return;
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
    const cfg = COLS[col];
    const valor = a[col];
    if (valor === null || valor === undefined || valor === "") return "—";
    return cfg.fmt ? cfg.fmt(valor) : valor;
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
              placeholder="Buscar por nombre o notas…"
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
          <Field
            label="Nombre"
            hint="¿No tienes los valores? Búscalos en USDA y Open Food Facts; solo se envía el nombre."
          >
            <div className="flex gap-2">
              <input
                className="input"
                value={form.nombre}
                onChange={(e) => setForm({ ...form, nombre: e.target.value })}
                placeholder="Arroz blanco cocido"
                required
              />
              <button
                type="button"
                className="btn-ghost shrink-0"
                onClick={() => buscarEnInternet(false)}
                disabled={!form.nombre.trim() || internet.cargando}
              >
                {internet.cargando ? <Spinner /> : <Icon name="search" size={16} />}
                Buscar en internet
              </button>
            </div>
          </Field>

          <fieldset className="rounded-2xl border border-slate-200 p-3 dark:border-slate-700">
            <legend className="px-1 text-xs font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              Valores nutricionales
            </legend>
            <div className="mb-3 flex flex-wrap items-end gap-2">
              <Field label="Para">
                <input
                  type="number"
                  min="0.1"
                  step="0.1"
                  className="input w-28"
                  value={form.cantidad}
                  onChange={(e) => setForm({ ...form, cantidad: e.target.value })}
                  required
                />
              </Field>
              <Field label="Unidad">
                <select
                  className="input w-32"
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
              <p className="pb-2.5 text-xs text-slate-500 dark:text-slate-400">
                Copia los de la etiqueta tal cual; la app los pasa a 100{" "}
                {form.unidad_base === "ml" ? "ml" : "g"}.
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-4">
              {NUTRIENTES.map(({ campo, label }) => (
                <Field key={campo} label={label}>
                  <input
                    type="number"
                    min="0"
                    step="0.1"
                    className="input"
                    value={form[campo]}
                    onChange={(e) => setForm({ ...form, [campo]: e.target.value })}
                    placeholder="—"
                  />
                </Field>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
              Deja vacío lo que no sepas: no se cuenta como 0.
            </p>
          </fieldset>

          <Field
            label="Peso de una unidad (g)"
            hint="Opcional. Permite registrar «2 unidades» en lugar de gramos."
          >
            <input
              type="number"
              min="0"
              step="0.1"
              className="input sm:w-48"
              value={form.peso_unidad}
              onChange={(e) => setForm({ ...form, peso_unidad: e.target.value })}
              placeholder="Ej.: 50 para un huevo"
            />
          </Field>

          <Field label="Notas">
            <textarea
              className="input min-h-[70px] resize-y"
              value={form.notas}
              onChange={(e) => setForm({ ...form, notas: e.target.value })}
              placeholder="Marca, preparación, alérgenos, de dónde sacaste los valores…"
            />
          </Field>
        </form>
      </Modal>

      <Modal
        open={internet.abierta}
        onClose={() => setInternet((b) => ({ ...b, abierta: false }))}
        title={`Buscar «${form.nombre.trim()}» en internet`}
        wide
      >
        {internet.cargando ? (
          <p className="flex items-center gap-2 py-6 text-sm text-slate-500 dark:text-slate-400">
            <Spinner className="text-brand-500" /> Consultando USDA y Open Food Facts…
          </p>
        ) : internet.error ? (
          <ErrorBox onRetry={() => buscarEnInternet(false)}>{internet.error}</ErrorBox>
        ) : (
          <div className="space-y-3">
            {internet.resultado?.candidatos?.length ? (
              <>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Valores por 100 g o 100 ml. Elige el que coincida con tu
                  alimento; podrás revisarlo antes de guardar.
                </p>
                <ListaCandidatos
                  candidatos={internet.resultado.candidatos}
                  onElegir={usarCandidato}
                  accion="Usar"
                />
              </>
            ) : (
              <Empty icon="search" title="Sin resultados">
                Prueba con otro nombre (más corto o sin marca) o escribe los
                valores de la etiqueta a mano.
              </Empty>
            )}
            <PieBusqueda
              resultado={internet.resultado}
              onBuscarWeb={() => buscarEnInternet(true)}
              buscandoWeb={internet.cargandoWeb}
            />
          </div>
        )}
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
        </div>
      </Modal>
    </div>
  );
}
