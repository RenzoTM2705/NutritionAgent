import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "../api.js";
import { cx } from "../utils.js";
import {
  Empty,
  ErrorBox,
  Icon,
  ListaCandidatos,
  SectionHeader,
  Spinner,
} from "../ui.jsx";

const SUGERENCIAS = [
  "Agregué 150 g de arroz blanco",
  "¿Cuántas calorías llevo hoy?",
  "Muéstrame el registro de hoy",
  "Busca en internet las calorías de la quinua",
  "Borré el último item",
];

export default function Chat({ refreshKey, notify, onRefresh, diaHoy }) {
  const [mensajes, setMensajes] = useState([]);
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [pendiente, setPendiente] = useState(null);
  const [error, setError] = useState("");
  const fin = useRef(null);

  useEffect(() => {
    fin.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [mensajes, pendiente, enviando]);

  const agregar = useCallback((mensaje) => {
    setMensajes((m) => [...m, { id: Date.now() + Math.random(), ...mensaje }]);
  }, []);

  const recibirResultado = useCallback(
    (resultado) => {
      agregar({
        rol: "bot",
        texto: resultado.mensaje || "(sin mensaje)",
        cambio: resultado.cambio,
        error: resultado.error === "busqueda",
        candidatos: resultado.datos?.candidatos?.length
          ? resultado.datos.candidatos
          : null,
      });
      if (resultado.requiere_confirmacion && resultado.operacion) {
        setPendiente(resultado);
      }
      if (resultado.cambio) onRefresh?.();
    },
    [agregar, onRefresh],
  );

  const enviar = useCallback(
    async (mensaje) => {
      const limpio = (mensaje ?? texto).trim();
      if (!limpio || enviando) return;
      setError("");
      setTexto("");
      setPendiente(null);
      agregar({ rol: "user", texto: limpio });
      setEnviando(true);
      try {
        const data = await call("responder", limpio, diaHoy);
        recibirResultado(data.resultado);
      } catch (e) {
        setError(e.message);
        agregar({
          rol: "bot",
          texto: e.message,
          error: true,
        });
      } finally {
        setEnviando(false);
      }
    },
    [agregar, diaHoy, enviando, recibirResultado, texto],
  );

  const confirmar = useCallback(async () => {
    if (!pendiente) return;
    setEnviando(true);
    setError("");
    try {
      const data = await call("confirmar", pendiente.operacion, diaHoy);
      setPendiente(null);
      recibirResultado(data.resultado);
    } catch (e) {
      setError(e.message);
      notify(e.message, "error");
    } finally {
      setEnviando(false);
    }
  }, [diaHoy, notify, pendiente, recibirResultado]);

  const cancelar = useCallback(() => {
    setPendiente(null);
    agregar({ rol: "sistema", texto: "Acción cancelada." });
  }, [agregar]);

  // Guarda una opción de la búsqueda en internet como alimento nuevo.
  const [guardados, setGuardados] = useState([]);
  const [guardandoClave, setGuardandoClave] = useState(null);
  const guardarCandidato = useCallback(
    async (c, clave) => {
      setGuardandoClave(clave);
      try {
        const alimento = await call("guardar_alimento", {
          nombre: c.nombre,
          unidad_base: c.unidad_base,
          kcal_por_100: c.kcal_por_100,
          proteina_g_por_100: c.proteina_g_por_100,
          grasa_g_por_100: c.grasa_g_por_100,
          carbo_g_por_100: c.carbo_g_por_100,
          notas: c.notas,
        });
        setGuardados((g) => [...g, clave]);
        agregar({
          rol: "sistema",
          texto: `«${alimento.nombre}» guardado en tus alimentos. Ya puedes registrarlo, por ejemplo: “comí 100 g de ${alimento.nombre.toLowerCase()}”.`,
        });
        // onRefresh avisa «Datos actualizados»; el aviso concreto va después
        // para que sea el que se vea.
        onRefresh?.();
        notify(`«${alimento.nombre}» guardado`);
      } catch (e) {
        notify(e.message, "error");
      } finally {
        setGuardandoClave(null);
      }
    },
    [agregar, notify, onRefresh],
  );

  return (
    <div className="flex h-[calc(100vh-10.5rem)] min-h-[360px] flex-col space-y-3">
      <SectionHeader
        title="Asistente"
        subtitle="Habla en lenguaje natural. Las acciones sensibles piden confirmación."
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
              />
            ))
          )}

          {enviando ? (
            <div className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400">
              <Spinner className="text-brand-500" /> Pensando…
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

function Burbuja({ mensaje, onGuardar, guardados, guardando }) {
  if (mensaje.rol === "sistema") {
    return (
      <p className="text-center text-xs text-slate-400 dark:text-slate-500">
        {mensaje.texto}
      </p>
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
              onElegir={(c, clave) => onGuardar(c, `${mensaje.id}-${clave}`)}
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
              Datos de Open Food Facts. Revisa que coincidan con tu producto.
            </p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
