import { useEffect, useRef, useState } from "react";
import { call } from "../api.js";
import { conocido } from "../nutrientes.js";
import { cx, kcal } from "../utils.js";
import { ErrorBox, Field, Icon, Modal, Spinner, useConfirmar } from "../ui.jsx";
import { Fila, conCantidad, textoTotal } from "./EstimacionComida.jsx";
import { prepararFoto } from "./Fotos.jsx";

const MAX_BYTES = 10 * 1024 * 1024;
const TIPOS = [
  { id: "texto", label: "Texto" },
  { id: "enlace", label: "Enlace" },
  { id: "foto", label: "Foto" },
  { id: "archivo", label: "PDF o Word" },
];
const POR_PORCION = [
  { campo: "proteina_g", etiqueta: "Proteína", unidad: "g" },
  { campo: "grasa_g", etiqueta: "Grasa", unidad: "g" },
  { campo: "carbo_g", etiqueta: "Carbohidratos", unidad: "g" },
  { campo: "sodio_mg", etiqueta: "Sodio", unidad: "mg" },
];

const leerArchivo = (archivo) =>
  new Promise((resolver, rechazar) => {
    const lector = new FileReader();
    lector.onload = () => resolver(lector.result);
    lector.onerror = () => rechazar(new Error("No se pudo abrir el archivo."));
    lector.readAsDataURL(archivo);
  });

const aPorciones = (texto) => {
  const n = Number(String(texto).trim().replace(",", "."));
  return n > 0 && n <= 1000 ? n : null;
};

const dividir = (valores, n) =>
  Object.fromEntries(Object.entries(valores || {}).map(([k, v]) => [k, conocido(v) ? v / n : v]));

/**
 * Importa una receta del usuario. Los cuatro caminos acaban en el mismo
 * borrador; los cálculos los hace Python y nada se guarda hasta confirmarlo.
 */
export default function ImportarReceta({ open, onClose, proveedor, notify, onGuardada }) {
  const [tipo, setTipo] = useState("texto");
  const [entrada, setEntrada] = useState({ texto: "", enlace: "", foto: null, archivo: null });
  const [borrador, setBorrador] = useState(null);
  const [ocupado, setOcupado] = useState("");
  const [error, setError] = useState("");
  const [nuevo, setNuevo] = useState("");
  const turno = useRef(0); // una respuesta que llega tras cerrar se descarta
  const confirmar = useConfirmar();

  useEffect(() => {
    if (!open) return;
    turno.current += 1;
    setTipo("texto");
    setEntrada({ texto: "", enlace: "", foto: null, archivo: null });
    setBorrador(null);
    setOcupado("");
    setError("");
    setNuevo("");
  }, [open]);

  const sinIA = !proveedor || proveedor.proveedor === "ninguno";
  const tipos = TIPOS.filter((t) => t.id !== "foto" || proveedor?.admite_fotos);
  const contenido =
    tipo === "foto" ? entrada.foto : tipo === "archivo" ? entrada.archivo?.datos : entrada[tipo].trim();

  const ejecutar = async (que, accion) => {
    const mio = turno.current;
    setOcupado(que);
    setError("");
    try {
      const r = await accion();
      return mio === turno.current ? r : null;
    } catch (e) {
      if (mio === turno.current) setError(e.message);
      return null;
    } finally {
      if (mio === turno.current) setOcupado("");
    }
  };

  const cerrar = async () => {
    if (
      (borrador || contenido) &&
      !(await confirmar({
        titulo: "Descartar la receta",
        mensaje: borrador
          ? `«${borrador.nombre || "La receta"}» aún no está guardada.`
          : "Lo que has añadido se perderá.",
        accion: "Descartar",
        peligro: true,
      }))
    ) {
      return;
    }
    turno.current += 1;
    onClose();
  };

  const leer = async () => {
    const r = await ejecutar("leer", () => call("importar_receta", tipo, contenido));
    if (r) setBorrador({ ...r, porciones: r.porciones ?? "", pasos: r.pasos.join("\n") });
  };

  const elegir = async (archivo) => {
    if (!archivo) return;
    const r = await ejecutar("abrir", async () => {
      if (tipo === "foto") return { foto: await prepararFoto(archivo) };
      if (archivo.size > MAX_BYTES) throw new Error("El archivo supera los 10 MB.");
      return { archivo: { nombre: archivo.name, datos: await leerArchivo(archivo) } };
    });
    if (r) setEntrada((x) => ({ ...x, ...r }));
  };

  const estimacion = borrador?.estimacion;
  const conEstimacion = (r) => r && setBorrador((b) => ({ ...b, estimacion: r }));
  const recalcular = async (lista) =>
    conEstimacion(await ejecutar("calcular", () => call("recalcular_estimacion", borrador.nombre || "Receta", lista)));
  const cambiarAlimento = async (indice, nombre) =>
    conEstimacion(
      await ejecutar("calcular", () =>
        call("cambiar_ingrediente", borrador.nombre || "Receta", estimacion.ingredientes, indice, nombre),
      ),
    );
  const agregar = async (ev) => {
    ev.preventDefault();
    if (!nuevo.trim()) return;
    const r = await ejecutar("calcular", () =>
      call("agregar_a_estimacion", borrador.nombre || "Receta", estimacion.ingredientes, nuevo.trim(), true),
    );
    if (r) {
      conEstimacion(r);
      setNuevo("");
    }
  };

  const porciones = borrador ? aPorciones(borrador.porciones) : null;
  const guardable = Boolean(
    borrador?.nombre.trim() && porciones && estimacion.ingredientes.some((i) => i.clave && i.cantidad),
  );
  const guardar = async () => {
    const r = await ejecutar("guardar", () =>
      call("guardar_receta_importada", {
        nombre: borrador.nombre,
        porciones,
        ingredientes: estimacion.ingredientes,
        pasos: borrador.pasos.split("\n").map((p) => p.trim()).filter(Boolean),
        url: borrador.url,
      }),
    );
    if (r) onGuardada(r.resultado.datos.receta);
  };

  const pie = borrador ? (
    <>
      <button type="button" className="btn-quiet" onClick={() => setBorrador(null)} disabled={Boolean(ocupado)}>
        Volver
      </button>
      <button type="button" className="btn-primary" onClick={guardar} disabled={Boolean(ocupado) || !guardable}>
        {ocupado === "guardar" ? <Spinner /> : <Icon name="check" size={16} />} Guardar receta
      </button>
    </>
  ) : (
    <>
      <button type="button" className="btn-ghost" onClick={cerrar}>
        Cancelar
      </button>
      <button type="button" className="btn-primary" onClick={leer} disabled={sinIA || Boolean(ocupado) || !contenido}>
        {ocupado === "leer" ? <Spinner /> : null} {ocupado === "leer" ? "Leyendo la receta…" : "Leer receta"}
      </button>
    </>
  );

  return (
    <Modal open={open} onClose={cerrar} title={borrador ? "Revisa la receta" : "Importar receta"} wide footer={pie}>
      <div className="space-y-4">
        {error ? (
          <div role="alert">
            <ErrorBox>{error}</ErrorBox>
          </div>
        ) : null}
        {borrador ? (
          <>
            {borrador.avisos.length ? (
              <ul className="space-y-1 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-400/[0.07] dark:text-amber-100">
                {borrador.avisos.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            ) : null}
            <div className="grid gap-3 sm:grid-cols-[1fr_9rem]">
              <Field label="Nombre">
                <input
                  className="input"
                  value={borrador.nombre}
                  onChange={(e) => setBorrador({ ...borrador, nombre: e.target.value })}
                  maxLength={100}
                />
              </Field>
              <Field label="Porciones">
                <input
                  className="input tabular"
                  inputMode="decimal"
                  value={borrador.porciones}
                  onChange={(e) => setBorrador({ ...borrador, porciones: e.target.value })}
                  aria-invalid={!porciones || undefined}
                />
              </Field>
            </div>
            <Totales estimacion={estimacion} porciones={porciones} calculando={ocupado === "calcular"} />
            <div className={cx("gap-5", tipo === "foto" && "grid md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]")}>
              {tipo === "foto" ? (
                <img
                  src={entrada.foto}
                  alt="Foto de la receta, para comparar"
                  className="max-h-[420px] w-full rounded-xl object-contain md:sticky md:top-0"
                />
              ) : null}
              <div className="min-w-0">
                <ul className="divide-y divide-slate-200/80 dark:divide-slate-800" aria-label="Ingredientes">
                  {estimacion.ingredientes.map((i, n) => (
                    <Fila
                      key={`${n}-${i.texto || i.nombre}`}
                      ingrediente={i}
                      bloqueado={Boolean(ocupado)}
                      onCantidad={(v) =>
                        recalcular(estimacion.ingredientes.map((x, k) => (k === n ? { ...conCantidad(x, v), aviso: null } : x)))
                      }
                      onAlimento={(nombre) => cambiarAlimento(n, nombre)}
                      onQuitar={() => recalcular(estimacion.ingredientes.filter((_, k) => k !== n))}
                    />
                  ))}
                </ul>
                <form className="mt-3 flex flex-wrap gap-2" onSubmit={agregar}>
                  <input
                    className="input min-w-0 flex-1 basis-40"
                    value={nuevo}
                    onChange={(e) => setNuevo(e.target.value)}
                    placeholder="Añadir otro ingrediente"
                    aria-label="Añadir otro ingrediente"
                    maxLength={80}
                    disabled={Boolean(ocupado)}
                  />
                  <button type="submit" className="btn-ghost shrink-0" disabled={Boolean(ocupado) || !nuevo.trim()}>
                    <Icon name="plus" size={15} /> Añadir
                  </button>
                </form>
              </div>
            </div>
            <Field label="Preparación (un paso por línea)">
              <textarea
                className="input min-h-28"
                value={borrador.pasos}
                onChange={(e) => setBorrador({ ...borrador, pasos: e.target.value })}
              />
            </Field>
          </>
        ) : (
          <>
            {sinIA ? (
              <p className="text-sm text-slate-600 dark:text-slate-300">
                Para leer una receta hace falta una IA. Actívala en Configuración o crea la receta a mano.
              </p>
            ) : null}
            <div className="segmented" role="group" aria-label="De dónde viene la receta">
              {tipos.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  aria-pressed={tipo === t.id}
                  disabled={Boolean(ocupado)}
                  onClick={() => {
                    setTipo(t.id);
                    setError("");
                  }}
                >
                  {t.label}
                </button>
              ))}
            </div>
            {tipo === "texto" ? (
              <Field label="Pega la receta completa">
                <textarea
                  className="input min-h-56"
                  value={entrada.texto}
                  onChange={(e) => setEntrada({ ...entrada, texto: e.target.value })}
                  placeholder={"Lentejas guisadas, 6 porciones\n500 g de lentejas\n1 cebolla…"}
                />
              </Field>
            ) : tipo === "enlace" ? (
              <Field label="Dirección de la página">
                <input
                  className="input"
                  type="url"
                  inputMode="url"
                  value={entrada.enlace}
                  onChange={(e) => setEntrada({ ...entrada, enlace: e.target.value })}
                  onKeyDown={(e) => e.key === "Enter" && contenido && !sinIA && !ocupado && leer()}
                  placeholder="https://"
                />
              </Field>
            ) : (
              <div>
                <label className="btn-ghost cursor-pointer focus-within:ring-2 focus-within:ring-brand-400/60">
                  <input
                    key={tipo}
                    type="file"
                    className="sr-only"
                    accept={tipo === "foto" ? "image/*" : ".pdf,.docx,.txt"}
                    onChange={(e) => {
                      elegir(e.target.files?.[0]);
                      e.target.value = "";
                    }}
                  />
                  {ocupado === "abrir" ? <Spinner /> : null}
                  {tipo === "foto" ? "Elegir foto" : "Elegir archivo"}
                </label>
                {tipo === "foto" && entrada.foto ? (
                  <img src={entrada.foto} alt="Foto de la receta" className="mt-3 max-h-72 rounded-xl object-contain" />
                ) : null}
                {tipo === "archivo" ? (
                  <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
                    {entrada.archivo?.nombre || "PDF, Word (.docx) o texto, hasta 10 MB y 20 páginas."}
                  </p>
                ) : null}
              </div>
            )}
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {proveedor?.es_local
                ? "La lee el modelo de este equipo. "
                : "Su contenido se enviará a tu proveedor de IA: no subas recetas médicas ni documentos con datos personales. "}
              Podrás revisarla antes de guardar.
            </p>
          </>
        )}
      </div>
    </Modal>
  );
}

function Totales({ estimacion: e, porciones, calculando }) {
  const n = porciones || 1;
  const porcion = { total: dividir(e.total, n), al_menos: dividir(e.al_menos, n) };
  const energia = porcion.total.kcal ?? porcion.al_menos.kcal;
  return (
    <div aria-live="polite" aria-busy={calculando || undefined}>
      <p className="tabular text-sm text-slate-600 dark:text-slate-300">
        {conocido(energia) ? (
          <>
            <span className="font-display text-2xl font-extrabold text-slate-950 dark:text-white">
              {conocido(porcion.total.kcal) ? "" : "al menos "}
              {kcal(energia)}
            </span>{" "}
            kcal {porciones ? "por porción" : "en toda la receta"}
          </>
        ) : (
          "Sin datos para calcular"
        )}{" "}
        {calculando ? <Spinner className="!h-3 !w-3" /> : null}
      </p>
      <dl className="tabular mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {POR_PORCION.map((c) => (
          <div key={c.campo} className="flex gap-1.5">
            <dt className="text-slate-500 dark:text-slate-400">{c.etiqueta}</dt>
            <dd className="font-medium text-slate-700 dark:text-slate-200">{textoTotal(porcion, c)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
