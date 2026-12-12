import { useEffect, useRef } from "react";
import { cx } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Icon,
  ListaCandidatos,
  PieBusqueda,
  SectionHeader,
  Spinner,
  useConfirmar,
} from "../ui.jsx";

const SUGERENCIAS = [
  "Agregué 150 g de arroz blanco",
  "¿Cuántas calorías llevo hoy?",
  "Muéstrame el registro de hoy",
  "Busca en internet las calorías de la quinua",
  "Borré el último item",
];

// La conversación vive en App (useConversacion): esta vista solo la pinta.
// Así, cambiar de pestaña no corta la petición en curso ni borra el chat.
export default function Chat({ conversacion }) {
  const {
    mensajes,
    texto,
    setTexto,
    enviando,
    pendiente,
    error,
    guardados,
    guardandoClave,
    enviar,
    confirmar,
    cancelar,
    guardarCandidato,
    registrarCantidad,
    buscarEnWeb,
    limpiar,
  } = conversacion;
  const confirmarModal = useConfirmar();
  const fin = useRef(null);

  useEffect(() => {
    fin.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [mensajes, pendiente, enviando]);

  const pedirLimpieza = async () => {
    if (enviando) return;
    const ok = await confirmarModal({
      titulo: "Limpiar conversación",
      mensaje:
        "Se borrarán los mensajes de esta conversación. Tus registros y alimentos no cambian.",
      accion: "Limpiar",
      peligro: true,
    });
    if (ok) limpiar();
  };

  return (
    <div className="flex h-[calc(100vh-10.5rem)] min-h-[360px] flex-col space-y-3">
      <SectionHeader
        title="Asistente"
        subtitle="Habla en lenguaje natural. La conversación se mantiene aunque cambies de pestaña."
        actions={
          <button
            type="button"
            className="btn-ghost"
            onClick={pedirLimpieza}
            disabled={enviando || mensajes.length === 0}
            title={
              enviando
                ? "Espera a que el asistente termine de responder"
                : "Borrar los mensajes de esta conversación"
            }
          >
            <Icon name="trash" size={16} /> Limpiar conversación
          </button>
        }
      />

      {error ? <ErrorBox>{error}</ErrorBox> : null}

      <div className="card flex min-h-0 flex-1 flex-col overflow-hidden">
        <div
          className={cx(
            "flex-1 space-y-3 overflow-y-auto p-4",
            mensajes.length === 0 && "flex flex-col justify-center",
          )}
          role="log"
          aria-live="polite"
          aria-label="Conversación con el asistente"
        >
          {mensajes.length === 0 ? (
            <Empty icon="chat" title="¿Qué comiste hoy?">
              Escribe o elige una sugerencia. Ejemplo: “agregué 150 g de arroz y
              2 huevos”.
            </Empty>
          ) : (
            mensajes.map((m) => (
              <Burbuja
                key={m.id}
                mensaje={m}
                onGuardar={guardarCandidato}
                guardados={guardados}
                guardando={guardandoClave}
                onBuscarWeb={buscarEnWeb}
                onRegistrar={registrarCantidad}
                ocupado={enviando}
              />
            ))
          )}

          {enviando ? (
            <div className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400">
              <Spinner className="text-brand-500" /> Pensando… puedes cambiar de
              pestaña, la respuesta te esperará aquí.
            </div>
          ) : null}

          {pendiente ? (
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-3 dark:border-amber-900/60 dark:bg-amber-950/40">
              <div className="flex items-start gap-2 text-sm text-amber-900 dark:text-amber-100">
                <Icon name="alerta" size={18} className="mt-0.5 shrink-0" />
                <p className="flex-1 font-medium">{pendiente.confirmacion}</p>
              </div>
              <div className="mt-3 flex justify-end gap-2">
                <button type="button" className="btn-ghost" onClick={cancelar}>
                  Cancelar
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={confirmar}
                  disabled={enviando}
                >
                  <Icon name="check" size={16} /> Confirmar
                </button>
              </div>
            </div>
          ) : null}

          <div ref={fin} />
        </div>

        <div className="border-t border-slate-100 p-3 dark:border-slate-800">
          <div className="mb-2 flex flex-wrap gap-1.5">
            {SUGERENCIAS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => enviar(s)}
                disabled={enviando}
                className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 transition hover:border-brand-300 hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50 disabled:opacity-50 dark:border-slate-700 dark:text-slate-300 dark:hover:border-brand-700 dark:hover:text-brand-300"
              >
                {s}
              </button>
            ))}
          </div>
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              enviar();
            }}
          >
            <textarea
              className="input min-h-[42px] max-h-32 resize-y"
              rows={1}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  enviar();
                }
              }}
              placeholder="Escribe un mensaje… (Enter para enviar)"
              aria-label="Mensaje para el asistente"
              disabled={enviando}
            />
            <button
              type="submit"
              className="btn-primary h-[42px]"
              disabled={enviando || !texto.trim()}
              aria-label="Enviar mensaje"
            >
              <Icon name="derecha" size={17} />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function Burbuja({ mensaje, onGuardar, guardados, guardando, onBuscarWeb, onRegistrar, ocupado }) {
  if (mensaje.rol === "sistema") {
    const accion = mensaje.accion;
    return (
      <div className="flex flex-col items-center gap-1.5">
        <p className="text-center text-xs text-slate-400 dark:text-slate-500">
          {mensaje.texto}
        </p>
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
  const esUsuario = mensaje.rol === "user";
  return (
    <div className={cx("flex", esUsuario ? "justify-end" : "justify-start")}>
      <div
        className={cx(
          "rounded-2xl px-3.5 py-2 text-sm",
          mensaje.candidatos ? "w-full max-w-2xl" : "max-w-[80%]",
          esUsuario
            ? "bg-brand-700 text-white"
            : mensaje.error
              ? "border border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/50 dark:text-rose-200"
              : "border border-slate-200 bg-white text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200",
        )}
      >
        <p className="whitespace-pre-wrap break-words">{mensaje.texto}</p>
        {mensaje.cambio ? (
          <span className="mt-1 inline-flex items-center gap-1 text-[11px] font-semibold opacity-80">
            <Icon name="check" size={12} /> Registro actualizado
          </span>
        ) : null}
        {mensaje.candidatos ? (
          <div className="mt-2.5">
            <ListaCandidatos
              candidatos={mensaje.candidatos}
              onElegir={(c, clave) => onGuardar(c, `${mensaje.id}-${clave}`, mensaje.busqueda)}
              hechos={guardados
                .filter((g) => g.startsWith(`${mensaje.id}-`))
                .map((g) => g.slice(`${mensaje.id}-`.length))}
              ocupado={
                guardando?.startsWith(`${mensaje.id}-`)
                  ? guardando.slice(`${mensaje.id}-`.length)
                  : null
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
              onBuscarWeb={
                ocupado
                  ? undefined
                  : () => onBuscarWeb(mensaje.busqueda.consulta, mensaje.busqueda)
              }
            />
          </div>
        ) : null}
      </div>
    </div>
  );
}
