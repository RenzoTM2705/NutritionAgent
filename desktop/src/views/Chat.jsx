import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { call } from "../api.js";
import { cx, diaCorto, kcal, num } from "../utils.js";
import { Icon, ListaCandidatos, PieBusqueda, Spinner, useConfirmar } from "../ui.jsx";
import Avatar from "../components/Avatar.jsx";
import Markdown from "../components/Markdown.jsx";
import EstimacionComida from "../components/EstimacionComida.jsx";
import { EtiquetaLeida, FotoElegida, prepararFoto } from "../components/Fotos.jsx";
import Reglas from "../components/Reglas.jsx";
import PanelDia from "../components/PanelDia.jsx";
import Historial from "../components/Historial.jsx";

const ICONO = `${import.meta.env.BASE_URL}brand/icono-128.png`;
const CLAVE_PANEL = "nutritionagent.panelDia";

// Mensajes que suelen terminar en una búsqueda en internet: el avatar y el
// visor pasan a cian («investigando») mientras se espera la respuesta.
const INVESTIGA = /\b(internet|web|busca|búscal|investiga|fuentes?|receta de|estudios?)\b/i;

function saludo() {
  const h = new Date().getHours();
  if (h < 12) return "Buenos días";
  if (h < 19) return "Buenas tardes";
  return "Buenas noches";
}

// Icono de cada ejemplo según la función que abre.
const ICONOS = {
  conversar: "plus",
  sugerir: "objetivo",
  objetivos: "objetivo",
  importar: "libro",
  foto: "camara",
  investigar: "mundo",
  buscar_receta_web: "libro",
  consultar_totales: "datos",
  agregar_receta: "plus",
};

function panelInicial() {
  const guardado = window.localStorage?.getItem(CLAVE_PANEL);
  if (guardado === "1") return true;
  if (guardado === "0") return false;
  return window.innerWidth >= 1180;
}

const MODOS = [
  { id: "auto", nombre: "Auto", ayuda: "Literatura médica y web según la pregunta" },
  { id: "web", nombre: "Web", ayuda: "Solo páginas web (Tavily)" },
  { id: "profundo", nombre: "Profundo", ayuda: "Más búsquedas y fuentes; tarda más y gasta más créditos" },
];

// La conversación vive en App (useConversacion): esta vista solo la pinta.
// Así, cambiar de pestaña no corta la petición en curso ni borra el chat.
export default function Chat({ conversacion, proveedor, historialPedido, ...props }) {
  const {
    mensajes,
    texto,
    setTexto,
    modo,
    setModo,
    enviando,
    pendiente,
    guardados,
    guardandoClave,
    enviar,
    ejecutarAccion,
    confirmar,
    cancelar,
    guardarCandidato,
    guardarReceta,
    registrarCantidad,
    enviarFoto,
    buscarEnWeb,
    limpiar,
  } = conversacion;
  const confirmarModal = useConfirmar();
  const fin = useRef(null);
  const entrada = useRef(null);
  const [panel, setPanel] = useState(panelInicial);
  const [historial, setHistorial] = useState(false);
  const [pulso, setPulso] = useState({ estado: "saludo", n: 0 });

  // Foto elegida y aún sin enviar; el error es de la propia foto.
  const [foto, setFoto] = useState(null);
  const [errorFoto, setErrorFoto] = useState("");
  const selectorFoto = useRef(null);

  const sinIA = proveedor?.proveedor === "ninguno";
  // Con un modelo sin visión la opción no aparece.
  const admiteFotos = !sinIA && Boolean(proveedor?.admite_fotos);
  const ultimoUsuario = useMemo(
    () => [...mensajes].reverse().find((m) => m.rol === "user")?.texto || "",
    [mensajes],
  );
  const investigando = enviando && (modo !== "auto" || INVESTIGA.test(ultimoUsuario));

  // El avatar reacciona a la última respuesta: celebra un cambio guardado,
  // «habla» al responder y muestra el error si algo falló.
  const ultimo = mensajes[mensajes.length - 1];
  useEffect(() => {
    if (!ultimo || ultimo.rol === "user") return;
    const estado = ultimo.error ? "error" : ultimo.cambio || ultimo.accion?.hecho ? "feliz" : "hablando";
    setPulso((p) => ({ estado, n: p.n + 1 }));
  }, [ultimo]);

  useEffect(() => {
    if (pulso.estado !== "error") return undefined;
    const t = setTimeout(() => setPulso((p) => ({ estado: "idle", n: p.n + 1 })), 4000);
    return () => clearTimeout(t);
  }, [pulso]);

  useEffect(() => {
    if (historialPedido) {
      setPanel(true);
      setHistorial(true);
    }
  }, [historialPedido]);

  useEffect(() => {
    // En la bienvenida no: el avatar y el saludo deben verse primero.
    if (!mensajes.length && !enviando) return;
    fin.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    // Solo con mensajes nuevos: editar una estimación no debe mover la vista.
  }, [mensajes.length, pendiente, enviando]);

  // Altura automática del compositor (hasta ~8 líneas).
  useLayoutEffect(() => {
    const el = entrada.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [texto]);

  useEffect(() => {
    if (!enviando) entrada.current?.focus();
  }, [enviando]);

  const alternarPanel = () => {
    setPanel((v) => {
      window.localStorage?.setItem(CLAVE_PANEL, v ? "0" : "1");
      return !v;
    });
  };

  const elegirFoto = async (archivo) => {
    if (!archivo) return;
    setErrorFoto("");
    try {
      setFoto(await prepararFoto(archivo));
    } catch (e) {
      setFoto(null);
      setErrorFoto(e.message);
    }
  };

  // Un botón lanza una operación, abre una pantalla o envía un ejemplo.
  const lanzarAccion = (a) => {
    if (a.operacion) return ejecutarAccion(a);
    if (a.mensaje) return enviar(a.mensaje);
    call("usar_funcion", a.destino, a.clave).catch(() => {});
    if (a.destino === "foto") return selectorFoto.current?.click();
    if (a.destino === "historial") return setHistorial(true);
    if (a.destino === "objetivos" || a.destino === "busqueda") return props.onNavigate?.("configuracion", a.destino);
    return props.onNavigate?.(a.destino);
  };

  const pedirLimpieza = async () => {
    if (enviando) return;
    const ok = await confirmarModal({
      titulo: "Nueva conversación",
      mensaje:
        "Se borrarán los mensajes de esta conversación. Tus registros, alimentos y recetas no cambian.",
      accion: "Empezar de nuevo",
    });
    if (ok) {
      limpiar();
      setPulso((p) => ({ estado: "saludo", n: p.n + 1 }));
    }
  };

  const estadoAvatar = enviando ? (investigando ? "investigando" : "pensando") : pulso.estado;
  const vacio = mensajes.length === 0;

  return (
    <div className="flex h-full min-h-0">
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Conversación">
        <header className="flex h-14 shrink-0 items-center gap-3 px-5">
          {!vacio ? (
            <>
              <Avatar key={`h-${pulso.n}`} estado={estadoAvatar} size={38} decorativo />
              <div className="min-w-0">
                <p className="font-display text-[15px] font-extrabold leading-tight text-slate-900 dark:text-white">
                  NutritionAgent
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400" aria-live="polite">
                  {enviando
                    ? investigando
                      ? "Buscando en internet…"
                      : "Pensando…"
                    : sinIA
                      ? "Modo solo memoria"
                      : proveedor && !proveedor.disponible
                        ? "IA sin conexión"
                        : "Listo para ayudarte"}
                </p>
              </div>
            </>
          ) : null}
          <div className="ml-auto flex items-center gap-1">
            {!vacio ? (
              <button
                type="button"
                className="btn-quiet !px-3 !py-1.5"
                onClick={pedirLimpieza}
                disabled={enviando}
                title={enviando ? "Espera a que el agente termine" : "Borrar esta conversación"}
              >
                <Icon name="plus" size={16} /> Nueva conversación
              </button>
            ) : null}
            <button
              type="button"
              className={cx("btn-icon h-9 w-9", panel && "bg-slate-200/70 text-slate-900 dark:bg-slate-800 dark:text-white")}
              onClick={alternarPanel}
              aria-pressed={panel}
              aria-label={panel ? "Ocultar el resumen del día" : "Mostrar el resumen del día"}
              title={panel ? "Ocultar el resumen del día" : "Mostrar el resumen del día"}
            >
              <Icon name="panel" size={18} />
            </button>
          </div>
        </header>

        <div
          className="min-h-0 flex-1 overflow-y-auto px-5"
          role="log"
          aria-live="polite"
          aria-label="Mensajes"
        >
          <div className={cx("mx-auto w-full max-w-[760px]", vacio ? "flex min-h-full flex-col justify-center py-6" : "space-y-6 pb-6 pt-2")}>
            {vacio ? (
              <Bienvenida
                estado={estadoAvatar}
                pulso={pulso.n}
                sinIA={sinIA}
                onAccion={lanzarAccion}
                ocupado={enviando}
                onConfigurar={() => props.onNavigate?.("configuracion", "ia")}
                diaHoy={props.diaHoy}
                refreshKey={props.refreshKey}
              />
            ) : (
              mensajes.map((m, i) => (
                <Mensaje
                  key={m.id}
                  mensaje={m}
                  onGuardar={guardarCandidato}
                  onGuardarReceta={guardarReceta}
                  guardados={guardados}
                  guardando={guardandoClave}
                  onBuscarWeb={buscarEnWeb}
                  onRegistrar={registrarCantidad}
                  onAccion={lanzarAccion}
                  esUltimo={i === mensajes.length - 1}
                  ocupado={enviando}
                  conversacion={conversacion}
                  diaHoy={props.diaHoy}
                />
              ))
            )}

            {enviando ? (
              <div className="flex items-center gap-3 text-sm text-slate-500 dark:text-slate-400">
                <img src={ICONO} alt="" width="28" height="28" className="h-7 w-7" />
                <span className="flex items-center gap-2">
                  {investigando ? "Buscando y contrastando fuentes" : "Pensando"}
                  <span className="flex gap-1" aria-hidden="true">
                    {[0, 1, 2].map((i) => (
                      <span
                        key={i}
                        className={cx(
                          "h-1.5 w-1.5 animate-pulse rounded-full",
                          investigando ? "bg-visor-400" : "bg-brand-500 dark:bg-brand-300",
                        )}
                        style={{ animationDelay: `${i * 160}ms` }}
                      />
                    ))}
                  </span>
                </span>
              </div>
            ) : null}

            {pendiente ? (
              <div className="ml-10 rounded-2xl bg-amber-50 p-4 dark:bg-amber-400/[0.07]">
                <div className="flex items-start gap-2 text-sm text-amber-950 dark:text-amber-100">
                  <Icon name="alerta" size={18} className="mt-0.5 shrink-0 text-amber-600 dark:text-amber-300" />
                  <p className="flex-1 font-medium">{pendiente.confirmacion}</p>
                </div>
                <div className="mt-3 flex justify-end gap-2">
                  <button type="button" className="btn-ghost" onClick={cancelar}>
                    Cancelar
                  </button>
                  <button type="button" className="btn-primary" onClick={confirmar} disabled={enviando}>
                    <Icon name="check" size={16} /> Confirmar
                  </button>
                </div>
              </div>
            ) : null}
            <div ref={fin} />
          </div>
        </div>

        <div className="shrink-0 px-5 pb-4 pt-1">
          <form
            className="mx-auto w-full max-w-[760px]"
            onSubmit={(e) => {
              e.preventDefault();
              enviar();
            }}
          >
            {admiteFotos && foto ? (
              <FotoElegida
                foto={foto}
                esLocal={proveedor?.es_local}
                ocupado={enviando}
                onCancelar={() => setFoto(null)}
                onEnviar={(tipo) => {
                  enviarFoto(foto, tipo);
                  setFoto(null);
                }}
              />
            ) : null}
            {errorFoto ? (
              <p className="mb-2 px-2 text-xs text-rose-700 dark:text-rose-300" role="alert">
                {errorFoto}
              </p>
            ) : null}
            <div
              className={cx(
                "relative flex items-end gap-2 rounded-[26px] bg-white p-2 pl-5 shadow-card ring-1 ring-slate-200 transition focus-within:ring-brand-500/60 dark:bg-slate-900 dark:shadow-none dark:ring-slate-800 dark:focus-within:shadow-visor dark:focus-within:ring-transparent",
                enviando && "dark:shadow-none",
              )}
            >
              {enviando ? (
                <span
                  aria-hidden="true"
                  className={cx(
                    "pointer-events-none absolute inset-x-8 -top-px h-[2px] animate-visor-scan rounded-full bg-no-repeat",
                    investigando
                      ? "bg-[linear-gradient(90deg,transparent,#4FD8E3,transparent)]"
                      : "bg-[linear-gradient(90deg,transparent,#6FF29A,transparent)]",
                  )}
                  style={{ backgroundSize: "40% 100%" }}
                />
              ) : null}
              <textarea
                ref={entrada}
                className="max-h-[220px] min-h-[24px] flex-1 resize-none self-center bg-transparent py-1.5 text-[15px] leading-6 text-slate-900 outline-none placeholder:text-slate-400 disabled:opacity-60 dark:text-slate-100 dark:placeholder:text-slate-500"
                rows={1}
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    enviar();
                  }
                }}
                placeholder={sinIA ? "El agente está desactivado (modo solo memoria)" : "Pregunta, registra o pide una receta…"}
                aria-label="Mensaje para NutritionAgent"
                disabled={enviando}
              />
              {admiteFotos ? (
                <>
                  <input
                    ref={selectorFoto}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    className="hidden"
                    onChange={(e) => {
                      elegirFoto(e.target.files?.[0]);
                      e.target.value = ""; // permite volver a elegir la misma
                    }}
                  />
                  <button
                    type="button"
                    className="btn-icon h-10 w-10 !rounded-full"
                    onClick={() => selectorFoto.current?.click()}
                    disabled={enviando}
                    aria-label="Añadir una foto de una etiqueta o un plato"
                    title="Foto de una etiqueta o un plato"
                  >
                    <Icon name="camara" size={20} />
                  </button>
                </>
              ) : null}
              <button
                type="submit"
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-300 text-slate-950 transition hover:bg-brand-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 focus-visible:ring-offset-white disabled:bg-slate-200 disabled:text-slate-400 dark:focus-visible:ring-offset-slate-900 dark:disabled:bg-slate-800 dark:disabled:text-slate-500"
                disabled={enviando || !texto.trim()}
                aria-label="Enviar mensaje"
              >
                {enviando ? <Spinner className="!h-4 !w-4" /> : <Icon name="enviar" size={19} />}
              </button>
            </div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 px-2">
              <SelectorModo modo={modo} onCambio={setModo} disabled={enviando || sinIA} />
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Enter envía · Mayús+Enter salto de línea · Revisa los valores antes de guardarlos.
              </p>
            </div>
          </form>
        </div>
      </section>

      {panel ? (
        <aside
          className="w-[340px] shrink-0 animate-slide-in bg-slate-200/40 dark:bg-[#0B100E]"
          aria-label="Resumen del día"
        >
          <PanelDia {...props} onHistorial={() => setHistorial(true)} />
        </aside>
      ) : null}

      <Historial
        open={historial}
        onClose={() => setHistorial(false)}
        refreshKey={props.refreshKey}
        setDiaHoy={props.setDiaHoy}
      />
    </div>
  );
}

function SelectorModo({ modo, onCambio, disabled }) {
  return (
    <fieldset className="flex items-center gap-1 disabled:opacity-60" disabled={disabled}>
      <legend className="sr-only">Cómo investigar las preguntas</legend>
      {MODOS.map((m) => (
        <label
          key={m.id}
          title={m.ayuda}
          className={cx(
            "cursor-pointer rounded-full px-2.5 py-1 text-xs font-medium transition focus-within:ring-2 focus-within:ring-visor-400/70",
            modo === m.id
              ? "bg-slate-200 text-slate-900 dark:bg-slate-800 dark:text-white"
              : "text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white",
          )}
        >
          <input
            type="radio"
            name="modo-investigacion"
            value={m.id}
            checked={modo === m.id}
            onChange={() => onCambio(m.id)}
            className="sr-only"
          />
          {m.nombre}
          <span className="sr-only">: {m.ayuda}</span>
        </label>
      ))}
    </fieldset>
  );
}

function Bienvenida({ estado, pulso, sinIA, onAccion, ocupado, onConfigurar, diaHoy, refreshKey }) {
  const [datos, setDatos] = useBienvenida(diaHoy, refreshKey, sinIA);
  const { proactiva, ejemplos } = datos;
  const ocultar = () => {
    setDatos((d) => ({ ...d, ejemplos: [] }));
    call("guardar_ejemplos_bienvenida", false).catch(() => {});
  };
  return (
    <div className="flex flex-col items-center text-center">
      {/* Más pequeño con propuesta, para que sus botones queden a la vista. */}
      <Avatar key={`b-${pulso}`} estado={estado} size={proactiva ? 104 : 176} />
      <h1 className="mt-2 font-display text-[32px] font-extrabold leading-tight text-slate-950 dark:text-white">
        {saludo()}. ¿Qué comiste hoy?
      </h1>
      <p className="mt-2 max-w-md text-[15px] text-slate-500 dark:text-slate-400">
        Cuéntamelo y lo registro. También busco valores nutricionales, recetas y
        respuestas con fuentes, solo sobre tu alimentación.
      </p>
      {sinIA ? (
        <p className="mt-4 rounded-xl bg-amber-50 px-4 py-2 text-sm text-amber-900 dark:bg-amber-400/[0.07] dark:text-amber-100">
          Estás en modo solo memoria.{" "}
          <button type="button" className="font-semibold underline underline-offset-2" onClick={onConfigurar}>
            Conecta un proveedor de IA
          </button>{" "}
          para hablar con el agente.
        </p>
      ) : null}
      {proactiva ? (
        <div className="mt-5 w-full rounded-2xl bg-brand-50 px-4 py-3.5 text-left dark:bg-brand-300/[0.06]">
          <div className="flex gap-3">
            <Icon name="chispa" size={17} className="mt-1 shrink-0 text-brand-700 dark:text-brand-300" />
            <div className="min-w-0 flex-1 text-sm">
              <Markdown texto={proactiva.mensaje} />
              <Acciones acciones={proactiva.acciones} onAccion={onAccion} ocupado={ocupado} />
            </div>
          </div>
        </div>
      ) : null}
      {ejemplos.length ? (
        <div className={cx("w-full", proactiva ? "mt-3" : "mt-8")}>
          <ul className="grid gap-2 sm:grid-cols-3" aria-label="Ejemplos">
            {ejemplos.map((a) => (
              <li key={a.etiqueta}>
                <button
                  type="button"
                  onClick={() => onAccion(a)}
                  disabled={ocupado}
                  className="group flex h-full w-full items-start gap-3 rounded-2xl bg-white px-4 py-3 text-left text-sm text-slate-700 shadow-card transition hover:-translate-y-px hover:text-slate-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 disabled:opacity-50 dark:bg-slate-900 dark:text-slate-300 dark:shadow-none dark:hover:bg-slate-800/80 dark:hover:text-white"
                >
                  <Icon
                    name={ICONOS[a.capacidad] || "chispa"}
                    size={17}
                    className="mt-0.5 shrink-0 text-brand-600 transition group-hover:text-brand-700 dark:text-brand-300"
                  />
                  {a.etiqueta}
                </button>
              </li>
            ))}
          </ul>
          <button type="button" className="btn-quiet mt-2 !px-3 !py-1.5 text-xs" onClick={ocultar}>
            Ocultar ejemplos
          </button>
        </div>
      ) : null}
    </div>
  );
}

const SIN_BIENVENIDA = { proactiva: null, ejemplos: [] };

// Propuesta del día y ejemplos: cálculo local, sin IA ni web.
function useBienvenida(diaHoy, refreshKey, sinIA) {
  const [datos, setDatos] = useState(SIN_BIENVENIDA);
  useEffect(() => {
    if (!diaHoy) return undefined;
    let vigente = true;
    call("bienvenida", diaHoy)
      .then((d) => vigente && setDatos(d || SIN_BIENVENIDA))
      .catch(() => vigente && setDatos(SIN_BIENVENIDA));
    return () => {
      vigente = false;
    };
  }, [diaHoy, refreshKey, sinIA]);
  return [datos, setDatos];
}

/** Botones con el siguiente paso. ``onOcultar`` solo si hay alguno sugerido. */
function Acciones({ acciones, onAccion, onOcultar, ocupado }) {
  if (!acciones?.length) return null;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-1.5" role="group" aria-label="Siguiente paso">
      {acciones.map((a) => (
        <button
          key={a.etiqueta}
          type="button"
          className="rounded-full bg-white px-3 py-1.5 text-left text-xs font-medium text-slate-700 transition hover:bg-brand-100 hover:text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 disabled:opacity-50 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-brand-300/10 dark:hover:text-brand-200"
          onClick={() => onAccion(a)}
          disabled={ocupado}
        >
          {a.etiqueta}
        </button>
      ))}
      {onOcultar && acciones.some((a) => a.clave) ? (
        <button
          type="button"
          className="btn-icon h-7 w-7"
          onClick={onOcultar}
          aria-label="Ocultar estas sugerencias"
          title="Ocultar. Si lo haces tres veces, dejan de aparecer"
        >
          <Icon name="x" size={13} />
        </button>
      ) : null}
    </div>
  );
}

/** Qué hacer con un mensaje que no se envió, o con una medición reconocida. */
function BotonesSalud({ mensaje, ocupado, onElegir }) {
  const { tipo, medicion } = mensaje.salud;
  if (mensaje.saludHecho) {
    return (
      <p className="mt-2 flex items-center gap-1.5 text-xs font-semibold text-slate-500 dark:text-slate-400">
        <Icon name="check" size={13} /> {mensaje.saludHecho}
      </p>
    );
  }
  if (!medicion && tipo !== "permiso") return null;
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {medicion ? (
        <button type="button" className="btn-primary" disabled={ocupado} onClick={() => onElegir(mensaje, "guardar")}>
          <Icon name="check" size={15} /> Guardar en Salud
        </button>
      ) : (
        <>
          <button type="button" className="btn-primary" disabled={ocupado} onClick={() => onElegir(mensaje, "editar")}>
            <Icon name="edit" size={15} /> Editar mensaje
          </button>
          <button type="button" className="btn-ghost" disabled={ocupado} onClick={() => onElegir(mensaje, "enviar")}>
            Enviarlo así
          </button>
        </>
      )}
    </div>
  );
}

function Avisos({ avisos }) {
  return (
    <ul className="mt-2.5 space-y-1">
      {avisos.map((a) => (
        <li key={a} className="flex items-start gap-1.5 text-xs text-amber-800 dark:text-amber-200/90">
          <Icon name="alerta" size={13} className="mt-0.5 shrink-0" />
          <span>{a}</span>
        </li>
      ))}
    </ul>
  );
}

function Fuentes({ fuentes }) {
  return (
    <ol className="mt-3 space-y-2">
      {fuentes.map((f, i) => {
        // Las recetas de la web no traen tipo de estudio: solo título y sitio.
        const datos = [f.tipo_texto, f.anio, f.revista || f.host].filter(Boolean);
        return (
          <li key={f.url} className="flex gap-2.5 text-xs leading-5">
            <span className="tabular w-4 shrink-0 text-right font-semibold text-visor-700 dark:text-visor-300">
              {f.n ?? i + 1}
            </span>
            <div className="min-w-0">
              <a
                href={f.url}
                target="_blank"
                rel="noreferrer"
                className="line-clamp-2 rounded font-medium text-slate-800 underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 dark:text-slate-100"
              >
                {f.titulo || f.url}
              </a>
              <p className="text-slate-500 dark:text-slate-400" title={f.motivos?.join(" · ")}>
                {datos.join(" · ")}
                {f.tipo_texto && f.nivel === "limitada" ? (
                  <span className="text-amber-700 dark:text-amber-300"> · evidencia limitada</span>
                ) : null}
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const guardable = (g) => Boolean(g.alimento_id && g.cantidad && g.unidad);

function RecetaPropuesta({ receta, guardada, onGuardar, ocupado }) {
  return (
    <div className="mt-3 rounded-2xl bg-slate-100/80 p-4 dark:bg-slate-900">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-display text-base font-extrabold text-slate-900 dark:text-white">{receta.nombre}</p>
          <p className="tabular text-xs text-slate-500 dark:text-slate-400">
            {receta.porciones ? `${num(receta.porciones, 0)} porciones` : "Porciones sin indicar"}
            {receta.kcal_porcion != null ? ` · ${kcal(receta.kcal_porcion)} kcal por porción` : ""}
          </p>
        </div>
        <button
          type="button"
          className={guardada ? "btn-ghost" : "btn-primary"}
          onClick={onGuardar}
          disabled={guardada || ocupado || !receta.ingredientes?.some(guardable)}
        >
          <Icon name={guardada ? "check" : "plus"} size={15} />
          {guardada ? "Guardada" : "Guardar receta"}
        </button>
      </div>
      <ul className="mt-3 space-y-1 text-sm">
        {receta.ingredientes?.map((g, i) => (
          <li key={i} className="flex items-baseline justify-between gap-3">
            <span className={cx("min-w-0 truncate", guardable(g) ? "text-slate-700 dark:text-slate-200" : "text-slate-500 dark:text-slate-400")}>
              {g.nombre}
              {!g.alimento_id ? (
                <span className="ml-1.5 text-[11px] font-semibold text-amber-700 dark:text-amber-300">sin datos guardados</span>
              ) : !g.cantidad ? (
                <span className="ml-1.5 text-[11px] font-semibold text-amber-700 dark:text-amber-300">sin cantidad</span>
              ) : null}
            </span>
            <span className="tabular shrink-0 text-xs text-slate-500 dark:text-slate-400" title={g.texto || undefined}>
              {g.cantidad != null
                ? `${num(g.cantidad, 0)} ${g.unidad === "unidad" ? "ud." : g.unidad || ""}`
                : g.texto || "—"}
            </span>
          </li>
        ))}
      </ul>
      <Reglas reglas={receta.reglas} titulo="Una porción con tus límites" className="mt-4" />
      {receta.ingredientes?.some((g) => !guardable(g)) ? (
        <p className="mt-3 text-[11px] text-slate-500 dark:text-slate-400">
          Solo se guardan los ingredientes que ya tienes en Alimentación y con cantidad. Pide al agente que busque los demás.
        </p>
      ) : null}
    </div>
  );
}

function Mensaje({
  mensaje,
  onGuardar,
  onGuardarReceta,
  guardados,
  guardando,
  onBuscarWeb,
  onRegistrar,
  onAccion,
  esUltimo,
  ocupado,
  conversacion,
  diaHoy,
}) {
  if (mensaje.rol === "sistema") {
    const accion = mensaje.accion;
    return (
      <div className="flex flex-col items-center gap-2">
        <p className="text-center text-xs text-slate-500 dark:text-slate-400">{mensaje.texto}</p>
        {accion ? (
          <button
            type="button"
            className={accion.hecho ? "btn-ghost" : "btn-primary"}
            onClick={() => onRegistrar(mensaje.id, accion)}
            disabled={accion.hecho || ocupado}
          >
            <Icon name={accion.hecho ? "check" : "plus"} size={15} />
            {accion.hecho
              ? `Registrado: ${accion.cantidad} ${accion.unidad}`
              : `Registrar ${accion.cantidad} ${accion.unidad} de ${accion.nombre} hoy`}
          </button>
        ) : null}
      </div>
    );
  }

  if (mensaje.rol === "user") {
    return (
      <div className="flex flex-col items-end gap-1.5">
        {mensaje.foto ? (
          <img src={mensaje.foto} alt="" className="max-h-52 max-w-[60%] rounded-2xl object-cover" />
        ) : null}
        <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-3xl rounded-br-lg bg-slate-200/80 px-4 py-2.5 text-[15px] leading-6 text-slate-900 dark:bg-slate-800 dark:text-slate-100">
          {mensaje.texto}
        </p>
      </div>
    );
  }

  return (
    <div className="flex gap-3">
      <img src={ICONO} alt="" width="28" height="28" className="mt-0.5 h-7 w-7 shrink-0" />
      <div className="min-w-0 flex-1">
        {mensaje.error ? (
          <p className="flex items-start gap-2 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:bg-rose-500/10 dark:text-rose-200">
            <Icon name="alerta" size={17} className="mt-0.5 shrink-0" />
            <span className="whitespace-pre-wrap">{mensaje.texto}</span>
          </p>
        ) : ["emergencia", "atencion"].includes(mensaje.salud?.tipo) ? (
          <div role="alert" className="flex items-start gap-2.5 rounded-2xl bg-rose-50 px-4 py-3 text-rose-900 dark:bg-rose-500/10 dark:text-rose-100">
            <Icon name="alerta" size={18} className="mt-1 shrink-0" />
            <Markdown texto={mensaje.texto} />
          </div>
        ) : (
          <Markdown texto={mensaje.texto} />
        )}
        {mensaje.salud ? (
          <BotonesSalud mensaje={mensaje} ocupado={ocupado} onElegir={conversacion.responderSalud} />
        ) : null}
        {mensaje.cambio ? (
          <span className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-brand-100 px-2.5 py-1 text-xs font-semibold text-brand-800 dark:bg-brand-300/10 dark:text-brand-300">
            <Icon name="check" size={13} /> Registro actualizado
          </span>
        ) : null}
        {mensaje.avisos?.length ? <Avisos avisos={mensaje.avisos} /> : null}
        {mensaje.fuentes?.length ? <Fuentes fuentes={mensaje.fuentes} /> : null}
        {mensaje.estimacion ? (
          <EstimacionComida
            estimacion={mensaje.estimacion}
            guardada={mensaje.estimacionGuardada}
            calculando={mensaje.calculando}
            ocupado={ocupado}
            fecha={mensaje.estimacionPara?.fecha || diaHoy}
            diaTexto={
              !mensaje.estimacionPara?.fecha || mensaje.estimacionPara.fecha === diaHoy
                ? "hoy"
                : `el ${diaCorto(mensaje.estimacionPara.fecha)}`
            }
            onCambiar={(ingredientes) => conversacion.cambiarEstimacion(mensaje, ingredientes)}
            onAgregar={(nombre) => conversacion.agregarAEstimacion(mensaje, nombre)}
            onGuardar={(registrar) => conversacion.guardarEstimacion(mensaje, registrar)}
          />
        ) : null}
        {mensaje.etiqueta ? (
          <EtiquetaLeida
            etiqueta={mensaje.etiqueta}
            foto={mensaje.foto}
            guardada={guardados.includes(`${mensaje.id}-etiqueta`)}
            ocupado={ocupado || guardando === `${mensaje.id}-etiqueta`}
            onGuardar={(datos) => conversacion.guardarEtiqueta(datos, `${mensaje.id}-etiqueta`)}
          />
        ) : null}
        {mensaje.receta ? (
          <RecetaPropuesta
            receta={mensaje.receta}
            guardada={guardados.includes(`${mensaje.id}-receta`)}
            ocupado={ocupado || guardando === `${mensaje.id}-receta`}
            onGuardar={() => onGuardarReceta?.(mensaje.receta, `${mensaje.id}-receta`)}
          />
        ) : null}
        {mensaje.candidatos ? (
          <div className="mt-3">
            <ListaCandidatos
              candidatos={mensaje.candidatos}
              onElegir={(c, clave) => onGuardar(c, `${mensaje.id}-${clave}`, mensaje.busqueda)}
              hechos={guardados
                .filter((g) => g.startsWith(`${mensaje.id}-`))
                .map((g) => g.slice(`${mensaje.id}-`.length))}
              ocupado={
                guardando?.startsWith(`${mensaje.id}-`) ? guardando.slice(`${mensaje.id}-`.length) : null
              }
            />
            <p className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
              Valores por 100 g o 100 ml. Revisa que coincidan con tu alimento.
            </p>
          </div>
        ) : null}
        {mensaje.busqueda ? (
          <div className="mt-2.5">
            <PieBusqueda
              resultado={mensaje.busqueda}
              onBuscarWeb={ocupado ? undefined : () => onBuscarWeb(mensaje.busqueda.consulta, mensaje.busqueda)}
            />
          </div>
        ) : null}
        <Acciones
          // Las sugeridas caducan con el siguiente mensaje; las de la respuesta, no.
          acciones={mensaje.acciones?.filter((a) => esUltimo || !a.clave)}
          onAccion={onAccion}
          onOcultar={() => conversacion.descartarAcciones(mensaje)}
          ocupado={ocupado}
        />
      </div>
    </div>
  );
}
