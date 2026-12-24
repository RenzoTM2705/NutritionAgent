import { useCallback, useEffect, useMemo, useState } from "react";
import { call } from "../api.js";
import CompletarDatos from "../components/CompletarDatos.jsx";
import { NUTRIENTES_EXTRA, conocido, extrasDe } from "../nutrientes.js";
import { UNIDADES_BASE, cx, kcal, num, slug } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Field,
  Icon,
  ListaCandidatos,
  Modal,
  PieBusqueda,
  Spinner,
  useConfirmar,
} from "../ui.jsx";

// Marca, fuente y datos extra ya no se piden: si un alimento antiguo los
// tiene, el backend los conserva al editar.

const VACIO = {
  id: "",
  nombre: "",
  unidad_base: "g",
  cantidad: 100,
  kcal: "",
  proteina: "",
  grasa: "",
  carbo: "",
  extras: {}, // por_100 -> texto del campo
  codigo: "",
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

// Reparto de las kcal entre macros (4/4/9 kcal por gramo).
function reparto(a) {
  const p = (a.proteina_g_por_100 ?? 0) * 4;
  const c = (a.carbo_g_por_100 ?? 0) * 4;
  const g = (a.grasa_g_por_100 ?? 0) * 9;
  const total = p + c + g;
  if (!total) return null;
  return [
    { label: "Proteína", valor: p / total, color: "bg-sky-400" },
    { label: "Carbohidratos", valor: c / total, color: "bg-amber-400" },
    { label: "Grasa", valor: g / total, color: "bg-rose-400" },
  ];
}

export default function Alimentos({ refreshKey, notify, preguntar, onNavigate }) {
  const [alimentos, setAlimentos] = useState([]);
  const [elegido, setElegido] = useState(null);
  const [usos, setUsos] = useState(null);
  const [busqueda, setBusqueda] = useState("");
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [modal, setModal] = useState(null); // 'form'
  const [editando, setEditando] = useState(false);
  const [form, setForm] = useState(VACIO);
  const [completando, setCompletando] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const confirmar = useConfirmar();
  const [internet, setInternet] = useState({
    abierta: false,
    cargando: false,
    cargandoWeb: false,
    error: "",
    resultado: null,
    consulta: "",
  });

  // web=true amplía a la web; USDA y Open Food Facts se reutilizan (caché).
  // El texto puede ser un nombre o un código de barras.
  const buscarEnInternet = async (web = false, texto = internet.consulta) => {
    const consulta = texto.trim();
    if (!consulta) return;
    setInternet((b) =>
      web
        ? { ...b, cargandoWeb: true }
        : { abierta: true, cargando: true, cargandoWeb: false, error: "", resultado: null, consulta },
    );
    try {
      const resultado = await call("buscar_alimento_internet", consulta, web);
      setInternet({ abierta: true, cargando: false, cargandoWeb: false, error: "", resultado, consulta });
    } catch (e) {
      if (web) {
        setInternet((b) => ({ ...b, cargandoWeb: false }));
        notify(e.message, "error");
      } else {
        setInternet({ abierta: true, cargando: false, cargandoWeb: false, error: e.message, resultado: null, consulta });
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
      extras: extrasDe(c),
      notas: f.notas.trim() ? `${f.notas.trim()}\n${c.notas}` : c.notas,
    }));
    setInternet((b) => ({ ...b, abierta: false }));
    notify("Valores copiados. Revísalos y pulsa Guardar.", "info");
  };

  const cargar = useCallback(async () => {
    setCargando(true);
    setError("");
    try {
      const lista = await call("alimentos");
      setAlimentos(lista || []);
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

  const actual = useMemo(
    () => filtrados.find((a) => a.id === elegido) || filtrados[0] || null,
    [filtrados, elegido],
  );

  // Dónde se usa el alimento elegido (recetas y días registrados).
  useEffect(() => {
    if (!actual) {
      setUsos(null);
      return undefined;
    }
    let vigente = true;
    setUsos(null);
    call("referencias_alimento", actual.id)
      .then((refs) => vigente && setUsos(refs || []))
      .catch(() => vigente && setUsos([]));
    return () => {
      vigente = false;
    };
  }, [actual, refreshKey]);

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
      extras: extrasDe(a),
      codigo: "",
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
        ...Object.fromEntries(
          NUTRIENTES_EXTRA.map((n) => [n.por100, numOrNull(form.extras[n.por100])]),
        ),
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

  return (
    <div className="space-y-4">
      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(260px,340px)_1fr]">
        <div className="flex min-h-0 flex-col gap-3">
          <div className="flex gap-2">
            <div className="relative flex-1">
              <Icon
                name="search"
                size={16}
                className="pointer-events-none absolute left-3 top-2.5 text-slate-400"
              />
              <input
                className="input pl-9"
                placeholder="Buscar alimento…"
                aria-label="Buscar alimentos"
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
              />
            </div>
            <button
              type="button"
              className="btn-primary shrink-0 !px-3"
              onClick={abrirNuevo}
              aria-label="Nuevo alimento"
              title="Nuevo alimento"
            >
              <Icon name="plus" size={18} />
            </button>
          </div>
          <p className="px-1 text-xs text-slate-500 dark:text-slate-400">
            {cargando ? "Cargando…" : `${alimentos.length} alimentos · kcal por 100 g o 100 ml`}
          </p>
          {filtrados.length === 0 && !cargando ? (
            <Empty icon="manzana" title={alimentos.length ? "Nada coincide" : "Aún no hay alimentos"}>
              {alimentos.length
                ? "Prueba con otra palabra."
                : "Pídele al agente que busque uno («busca las calorías de la palta») o créalo con +."}
            </Empty>
          ) : (
            <ul className="-mx-1 max-h-[calc(100vh-15rem)] space-y-0.5 overflow-y-auto pr-1" aria-label="Alimentos">
              {filtrados.map((a) => {
                const activo = actual?.id === a.id;
                return (
                  <li key={a.id}>
                    <button
                      type="button"
                      onClick={() => setElegido(a.id)}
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
                          {a.nombre}
                        </span>
                        <span className="tabular block text-xs text-slate-500 dark:text-slate-400">
                          P {num(a.proteina_g_por_100)} · C {num(a.carbo_g_por_100)} · G {num(a.grasa_g_por_100)}
                        </span>
                      </span>
                      <span className="tabular text-sm font-bold text-slate-700 dark:text-slate-200">
                        {kcal(a.kcal_por_100)}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {actual ? (
          <FichaAlimento
            alimento={actual}
            usos={usos}
            onEditar={() => abrirEditar(actual)}
            onEliminar={() => eliminar(actual)}
            onCompletar={() => setCompletando(actual)}
            onPreguntar={(t) => preguntar?.(t)}
            onVerReceta={() => onNavigate?.("recetas")}
          />
        ) : null}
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
                onClick={() => buscarEnInternet(false, form.nombre)}
                disabled={!form.nombre.trim() || internet.cargando}
              >
                {internet.cargando ? <Spinner /> : <Icon name="search" size={16} />}
                Buscar en internet
              </button>
            </div>
          </Field>

          <Field
            label="Código de barras"
            hint="Opcional, para productos envasados. Se consulta en Open Food Facts."
          >
            <div className="flex gap-2">
              <input
                className="input tabular sm:w-60"
                inputMode="numeric"
                autoComplete="off"
                value={form.codigo}
                onChange={(e) => setForm({ ...form, codigo: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key !== "Enter") return;
                  e.preventDefault(); // Enter busca; no guarda el alimento a medias
                  if (form.codigo.replace(/\D/g, "").length >= 8) buscarEnInternet(false, form.codigo);
                }}
                placeholder="7750243063127"
              />
              <button
                type="button"
                className="btn-ghost shrink-0"
                onClick={() => buscarEnInternet(false, form.codigo)}
                disabled={form.codigo.replace(/\D/g, "").length < 8 || internet.cargando}
              >
                Buscar código
              </button>
            </div>
          </Field>

          <fieldset className="rounded-2xl border border-slate-200 p-3 dark:border-slate-800">
            <legend className="px-1 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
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
            <h3 className="mb-2 mt-4 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
              Minerales y otros (opcional)
            </h3>
            <div className="grid gap-3 sm:grid-cols-3">
              {NUTRIENTES_EXTRA.map((n) => (
                <Field key={n.campo} label={`${n.etiqueta} (${n.unidad})`}>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    className="input"
                    value={form.extras[n.por100] ?? ""}
                    onChange={(e) =>
                      setForm({ ...form, extras: { ...form.extras, [n.por100]: e.target.value } })
                    }
                    placeholder="—"
                  />
                </Field>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
              ¿La etiqueta dice sal? 1 g de sal son 400 mg de sodio.
            </p>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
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
        title={`Buscar «${internet.consulta}» en internet`}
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

      <CompletarDatos
        alimento={completando}
        onClose={() => setCompletando(null)}
        notify={notify}
        onGuardado={() => {
          setCompletando(null);
          cargar();
        }}
      />
    </div>
  );
}

function FichaAlimento({ alimento: a, usos, onEditar, onEliminar, onCompletar, onPreguntar, onVerReceta }) {
  const partes = reparto(a);
  const unidad = a.unidad_base === "ml" ? "ml" : "g";
  const porcion = a.peso_referencia_g;
  const filas = [
    ["Energía", a.kcal_por_100, "kcal", 0],
    ["Proteína", a.proteina_g_por_100, "g", 1],
    ["Carbohidratos", a.carbo_g_por_100, "g", 1],
    ["Grasa", a.grasa_g_por_100, "g", 1],
    ...NUTRIENTES_EXTRA.filter((n) => conocido(a[n.por100])).map((n) => [
      n.etiqueta,
      a[n.por100],
      n.unidad,
      n.unidad === "mg" ? 0 : 1,
    ]),
  ];
  const faltan = [
    ...filas.slice(0, 4).filter(([, v]) => !conocido(v)).map(([label]) => label),
    ...NUTRIENTES_EXTRA.filter((n) => !conocido(a[n.por100])).map((n) => n.etiqueta),
  ];
  const recetas = (usos || []).filter((u) => u.tipo === "receta");
  const dias = new Set((usos || []).filter((u) => u.tipo !== "receta").map((u) => u.fecha));
  return (
    <article className="card animate-fade-up p-6" key={a.id} aria-labelledby="ficha-nombre">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 id="ficha-nombre" className="font-display text-2xl font-extrabold text-slate-950 dark:text-white">
            {a.nombre}
          </h2>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Valores por 100 {unidad}
            {a.fuente ? ` · Fuente: ${a.fuente}` : ""}
            {a.marca ? ` · ${a.marca}` : ""}
          </p>
        </div>
        <div className="flex gap-1">
          <button type="button" className="btn-ghost" onClick={onEditar}>
            <Icon name="edit" size={16} /> Editar
          </button>
          <button type="button" className="btn-icon-danger h-9 w-9" onClick={onEliminar} aria-label={`Eliminar ${a.nombre}`} title="Eliminar">
            <Icon name="trash" size={17} />
          </button>
        </div>
      </div>

      <div className="mt-6 grid gap-8 md:grid-cols-[1fr_1.2fr]">
        <div>
          <p className="tabular font-display text-5xl font-extrabold leading-none text-slate-950 dark:text-white">
            {kcal(a.kcal_por_100)}
            <span className="ml-2 font-sans text-base font-semibold text-slate-500 dark:text-slate-400">kcal</span>
          </p>
          {partes ? (
            <div className="mt-5">
              <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800" aria-hidden="true">
                {partes.map((p) => (
                  <span key={p.label} className={p.color} style={{ width: `${p.valor * 100}%` }} />
                ))}
              </div>
              <ul className="mt-3 space-y-1.5 text-sm">
                {partes.map((p) => (
                  <li key={p.label} className="flex items-center gap-2">
                    <span className={cx("h-2 w-2 rounded-full", p.color)} aria-hidden="true" />
                    <span className="text-slate-600 dark:text-slate-300">{p.label}</span>
                    <span className="tabular ml-auto font-semibold text-slate-800 dark:text-slate-100">
                      {Math.round(p.valor * 100)}% de las kcal
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="mt-4 text-sm text-slate-500 dark:text-slate-400">
              Faltan macros para calcular su reparto.
            </p>
          )}
        </div>

        <div>
        <table className="w-full self-start text-sm">
          <caption className="sr-only">Valores nutricionales de {a.nombre}</caption>
          <thead>
            <tr className="text-xs text-slate-500 dark:text-slate-400">
              <th scope="col" className="pb-2 text-left font-semibold">Nutriente</th>
              <th scope="col" className="pb-2 text-right font-semibold">100 {unidad}</th>
              {porcion ? (
                <th scope="col" className="pb-2 text-right font-semibold">1 unidad ({num(porcion, 0)} g)</th>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {filas.map(([label, v, u, d]) => (
              <tr key={label} className="border-t border-slate-100 dark:border-slate-800">
                <th scope="row" className="py-2.5 text-left font-medium text-slate-700 dark:text-slate-200">{label}</th>
                <td className="tabular py-2.5 text-right text-slate-800 dark:text-slate-100">
                  {v === null || v === undefined ? "—" : `${num(v, d)} ${u}`}
                </td>
                {porcion ? (
                  <td className="tabular py-2.5 text-right text-slate-600 dark:text-slate-300">
                    {v === null || v === undefined ? "—" : `${num((v * porcion) / 100, d)} ${u}`}
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
        {faltan.length ? (
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-slate-100 pt-3 dark:border-slate-800">
            <p className="min-w-0 flex-1 basis-48 text-xs text-slate-500 dark:text-slate-400">
              Sin dato: {faltan.join(", ").toLowerCase()}.
            </p>
            <button type="button" className="btn-ghost shrink-0" onClick={onCompletar}>
              <Icon name="search" size={16} /> Completar datos
            </button>
          </div>
        ) : null}
        </div>
      </div>

      {a.notas ? (
        <div className="mt-6">
          <h3 className="text-[13px] font-semibold text-slate-600 dark:text-slate-300">Notas</h3>
          <p className="mt-1 whitespace-pre-line text-sm text-slate-600 dark:text-slate-300">{a.notas}</p>
        </div>
      ) : null}

      <div className="mt-6 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-slate-100 pt-5 text-sm dark:border-slate-800">
        <p className="text-slate-500 dark:text-slate-400">
          {usos === null ? (
            "Buscando dónde se usa…"
          ) : usos.length === 0 ? (
            "Aún no lo usas en recetas ni registros."
          ) : (
            <>
              {recetas.length ? (
                <>
                  En{" "}
                  <button type="button" className="font-semibold text-brand-700 underline decoration-brand-500/40 underline-offset-2 dark:text-brand-300" onClick={onVerReceta}>
                    {recetas.length} {recetas.length === 1 ? "receta" : "recetas"}
                  </button>
                  {dias.size ? " · " : ""}
                </>
              ) : null}
              {dias.size ? `Registrado ${dias.size} ${dias.size === 1 ? "día" : "días"}` : ""}
            </>
          )}
        </p>
        <div className="ml-auto flex flex-wrap gap-2">
          <button
            type="button"
            className="btn-quiet"
            onClick={() => onPreguntar(`¿Qué beneficios y precauciones tiene ${a.nombre.toLowerCase()}? Busca fuentes.`)}
          >
            <Icon name="mundo" size={16} /> Investigar
          </button>
          <button
            type="button"
            className="btn-quiet"
            onClick={() => onPreguntar(`Comí 100 ${unidad} de ${a.nombre.toLowerCase()}`)}
          >
            <Icon name="chat" size={16} /> Registrar con el agente
          </button>
        </div>
      </div>
    </article>
  );
}
