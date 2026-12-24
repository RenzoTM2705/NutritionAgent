import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { NUTRIENTES_EXTRA, cantidadDe, conocido } from "./nutrientes.js";
import { cx } from "./utils.js";

const PATHS = {
  hoy: "M12 3v2m0 14v2m9-9h-2M5 12H3m15.36-6.36-1.42 1.42M7.05 16.95l-1.41 1.41m12.72 0-1.41-1.41M7.05 7.05 5.64 5.64M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z",
  registro: "M7 3h10a2 2 0 0 1 2 2v16l-3-2-2 2-2-2-2 2-3-2V5a2 2 0 0 1 2-2Zm2 5h6M9 12h6M9 16h4",
  alimentos: "M12 7c2.5 0 4 1.8 4 4.2 0 3.4-2.7 6.2-6 8.8-3.3-2.6-6-5.4-6-8.8C4 8.8 5.5 7 8 7c1.6 0 2.7.9 4 2.4C13.3 7.9 14.4 7 16 7h-4Z",
  recetas: "M4 5a2 2 0 0 1 2-2h9l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5Zm11-2v5h5M8 12h8M8 16h6",
  chat: "M21 12a8 8 0 0 1-8 8H7l-4 2 1.2-4.2A8 8 0 1 1 21 12Z",
  ajustes: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm7.4-3a7.4 7.4 0 0 0-.1-1.2l2-1.5-2-3.4-2.3.9a7.5 7.5 0 0 0-2-1.2L14.6 3h-4l-.4 2.6c-.7.3-1.4.7-2 1.2l-2.3-.9-2 3.4 2 1.5a7.4 7.4 0 0 0 0 2.4l-2 1.5 2 3.4 2.3-.9c.6.5 1.3.9 2 1.2l.4 2.6h4l.4-2.6c.7-.3 1.4-.7 2-1.2l2.3.9 2-3.4-2-1.5c.1-.4.1-.8.1-1.2Z",
  plus: "M12 5v14M5 12h14",
  trash: "M4 7h16M9 7V4h6v3m-8 0 1 13h8l1-13",
  edit: "M4 20h4l11-11-4-4L4 16v4Zm10-14 4 4",
  search: "m20 20-4.5-4.5M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0Z",
  refresh: "M20 11a8 8 0 0 0-14.6-4L4 9m0-4v4h4m-4 4a8 8 0 0 0 14.6 4L20 15m0 4v-4h-4",
  check: "m5 13 4 4L19 7",
  x: "M6 6l12 12M18 6 6 18",
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z",
  key: "M15 7a4 4 0 1 0 2.6 7L21 10.6V8h-2.6L15 10.6M7 15l-3 3v2h2l3-3",
  alerta: "M12 9v4m0 4h.01M10.3 4.3 2.6 18a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0Z",
  info: "M12 11v5m0-8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z",
  derecha: "m9 5 7 7-7 7",
  abajo: "m5 9 7 7 7-7",
  fuego: "M12 22c4 0 7-2.6 7-6.5 0-3-1.8-5.2-3.5-7C14 6.8 13 5 13 3c0 0-1 2.5-3 4.2-1.7 1.5-5 3.4-5 8.3C5 19.4 8 22 12 22Z",
  proteina: "M6 3v18M18 3v18M6 8h12M6 16h12",
  grasa: "M12 3c3 4 6 6.6 6 10a6 6 0 1 1-12 0c0-3.4 3-6 6-10Z",
  carbo: "M4 19h16M6 19V9m6 10V5m6 14v-7",
  balanza: "M12 3v18M5 7h14M7 7l-4 8h8L7 7Zm10 0-4 8h8l-4-8Z",
  columnas: "M4 5h16v14H4V5Zm5 0v14m6-14v14",
  calendario:
    "M7 3v3m10-3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Z",
  izquierda: "m15 5-7 7 7 7",
  arriba: "M12 19V5m-6 6 6-6 6 6",
  enviar: "M12 19V5m-6 6 6-6 6 6",
  detener: "M7 7h10v10H7z",
  manzana:
    "M12 7.5c-1.3-1-2.7-1.5-4-1.2C5.4 6.8 4 9.2 4 12c0 4.2 2.9 9 5.3 9 .9 0 1.6-.6 2.7-.6s1.8.6 2.7.6C17.1 21 20 16.2 20 12c0-2.8-1.4-5.2-4-5.7-1.3-.3-2.7.2-4 1.2Zm0 0c0-2 .8-3.7 2.5-4.5",
  plato: "M3 12a9 9 0 1 0 18 0 9 9 0 0 0-18 0Zm4 0a5 5 0 1 0 10 0 5 5 0 0 0-10 0Z",
  panel: "M4 5h16v14H4V5Zm11 0v14",
  historial: "M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2",
  mundo:
    "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm-9-9h18M12 3c2.3 2.5 3.5 5.5 3.5 9s-1.2 6.5-3.5 9c-2.3-2.5-3.5-5.5-3.5-9S9.7 5.5 12 3Z",
  chispa: "M12 3v4m0 10v4M3 12h4m10 0h4M6.3 6.3l2.5 2.5m6.4 6.4 2.5 2.5m0-11.4-2.5 2.5m-6.4 6.4-2.5 2.5",
  usuario: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 9a7 7 0 0 1 14 0",
  objetivo: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-4a5 5 0 1 0 0-10 5 5 0 0 0 0 10Zm0-4a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z",
  actividad: "M3 12h4l3-8 4 16 3-8h4",
  cerebro: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a3 3 0 0 0-3-1Zm6 0a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1",
  paleta: "M12 21a9 9 0 1 1 9-9c0 2-1.5 3-3 3h-2a2 2 0 0 0-1.4 3.4c.6.7.2 2.6-2.6 2.6ZM7.5 11h.01M10 7.5h.01M14.5 7.5h.01",
  datos: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3Zm0 0v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  libro: "M4 5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2V5Zm0 15a2 2 0 0 0 2 2h13v-4",
  enlace: "M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1",
  mas: "M12 5v14M5 12h14",
  pieza:
    "M9 5a2 2 0 1 1 4 0v1h4a1 1 0 0 1 1 1v4h1a2 2 0 1 1 0 4h-1v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h3V5Z",
  camara: "M4 8a2 2 0 0 1 2-2h2l1.5-2h5L16 6h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8Zm11.5 4.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0Z",
};

export function Icon({ name, size = 18, className = "" }) {
  const d = PATHS[name] || PATHS.info;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  );
}

export function Pill({ children, tone = "slate", className = "", ...rest }) {
  const tones = {
    slate: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
    brand:
      "bg-brand-100 text-brand-800 dark:bg-brand-300/10 dark:text-brand-300",
    visor: "bg-cyan-50 text-cyan-800 dark:bg-visor-400/10 dark:text-visor-300",
    amber:
      "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200",
    rose: "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-200",
  };
  return (
    <span
      {...rest}
      className={cx(
        "inline-flex max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Stat({ icon, label, value, unit, hint, tone = "brand" }) {
  const tones = {
    brand: "bg-brand-50 text-brand-700 dark:bg-brand-300/10 dark:text-brand-300",
    sky: "bg-sky-50 text-sky-600 dark:bg-sky-900/30 dark:text-sky-300",
    amber: "bg-amber-50 text-amber-600 dark:bg-amber-900/30 dark:text-amber-300",
    rose: "bg-rose-50 text-rose-600 dark:bg-rose-900/30 dark:text-rose-300",
  };
  return (
    <div className="card p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[13px] font-semibold text-slate-500 dark:text-slate-400">
            {label}
          </p>
          <p className="mt-2 flex items-baseline gap-1">
            <span className="text-2xl font-bold tabular-nums text-slate-900 dark:text-white">
              {value}
            </span>
            {unit ? (
              <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                {unit}
              </span>
            ) : null}
          </p>
          {hint ? (
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{hint}</p>
          ) : null}
        </div>
        {icon ? (
          <span className={cx("rounded-xl p-2", tones[tone])}>
            <Icon name={icon} size={20} />
          </span>
        ) : null}
      </div>
    </div>
  );
}

export function Spinner({ className = "" }) {
  return (
    <span
      className={cx(
        "inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent",
        className,
      )}
      role="status"
      aria-label="Cargando"
    />
  );
}

export function Empty({ icon = "info", title, children }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-12 text-center">
      <span className="rounded-2xl bg-slate-100 p-3 text-slate-500 dark:bg-slate-900 dark:text-slate-400">
        <Icon name={icon} size={26} />
      </span>
      <p className="font-display text-base font-bold text-slate-800 dark:text-slate-100">{title}</p>
      {children ? (
        <div className="max-w-md text-sm text-slate-500 dark:text-slate-400">
          {children}
        </div>
      ) : null}
    </div>
  );
}

export function ErrorBox({ children, onRetry }) {
  if (!children) return null;
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200">
      <Icon name="alerta" size={18} className="mt-0.5 shrink-0" />
      <div className="flex-1">{children}</div>
      {onRetry ? (
        <button
          type="button"
          className="rounded font-semibold underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500/50"
          onClick={onRetry}
        >
          Reintentar
        </button>
      ) : null}
    </div>
  );
}

export function Field({ label, hint, children, className = "" }) {
  return (
    <label className={cx("block", className)}>
      <span className="label">{label}</span>
      {children}
      {hint ? (
        <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">
          {hint}
        </span>
      ) : null}
    </label>
  );
}

const FOCALIZABLES =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

// Modales abiertos, del más antiguo al más reciente. Solo el último responde
// a Escape y a Tab, para que una confirmación abierta sobre un formulario no
// cierre los dos a la vez.
const pilaModales = [];

export function Modal({
  open,
  title,
  children,
  footer,
  onClose,
  wide = false,
  compact = false,
  role = "dialog",
  describedBy,
  drawer = false,
}) {
  const tituloId = useId();
  const panel = useRef(null);
  const cerrar = useRef(onClose);
  cerrar.current = onClose;

  useEffect(() => {
    if (!open) return undefined;
    const marca = {};
    pilaModales.push(marca);
    const anterior = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    // Enfocar el control marcado con data-autofocus o, si no hay, el primer
    // campo, para que el teclado no se quede detrás.
    const temporizador = window.setTimeout(() => {
      const marcado = panel.current?.querySelector("[data-autofocus]");
      const campo = panel.current?.querySelector(
        'input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled])',
      );
      const primero = panel.current?.querySelector(FOCALIZABLES);
      (marcado || campo || primero || panel.current)?.focus();
    }, 0);

    const onKey = (e) => {
      if (pilaModales[pilaModales.length - 1] !== marca) return;
      if (e.key === "Escape") {
        if (e.defaultPrevented || e.target?.tagName === "SELECT") return;
        e.preventDefault();
        cerrar.current?.();
        return;
      }
      if (e.key !== "Tab" || !panel.current) return;
      const controles = Array.from(panel.current.querySelectorAll(FOCALIZABLES));
      if (!controles.length) return;
      const primero = controles[0];
      const ultimo = controles[controles.length - 1];
      if (!panel.current.contains(document.activeElement)) {
        e.preventDefault();
        (e.shiftKey ? ultimo : primero).focus();
        return;
      }
      if (e.shiftKey && document.activeElement === primero) {
        e.preventDefault();
        ultimo.focus();
      } else if (!e.shiftKey && document.activeElement === ultimo) {
        e.preventDefault();
        primero.focus();
      }
    };

    document.addEventListener("keydown", onKey);
    return () => {
      const i = pilaModales.indexOf(marca);
      if (i !== -1) pilaModales.splice(i, 1);
      window.clearTimeout(temporizador);
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      if (anterior instanceof HTMLElement) anterior.focus();
    };
  }, [open]);

  if (!open) return null;
  return (
    <div
      className={cx(
        "fixed inset-0 z-50 flex",
        drawer ? "justify-end" : "items-center justify-center p-4",
      )}
    >
      <div
        className="absolute inset-0 bg-slate-950/60 animate-fade-up"
        onClick={onClose}
      />
      <div
        ref={panel}
        className={cx(
          "relative z-10 flex w-full flex-col overflow-hidden bg-white shadow-pop outline-none dark:bg-slate-900 dark:ring-1 dark:ring-white/[0.06]",
          drawer
            ? "h-full max-w-3xl animate-slide-in"
            : "max-h-[90vh] animate-fade-up rounded-2xl",
          !drawer && (wide ? "max-w-3xl" : compact ? "max-w-md" : "max-w-xl"),
        )}
        role={role}
        aria-modal="true"
        aria-labelledby={tituloId}
        aria-describedby={describedBy}
        tabIndex={-1}
      >
        <div className="flex shrink-0 items-center justify-between border-b border-slate-100 px-5 py-4 dark:border-slate-800">
          <h2
            id={tituloId}
            className="font-display text-lg font-bold text-slate-900 dark:text-white"
          >
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="btn-icon"
            aria-label="Cerrar"
          >
            <Icon name="x" size={18} />
          </button>
        </div>
        <div
          className={cx(
            "overflow-y-auto px-5 py-4",
            drawer ? "flex-1" : "max-h-[calc(90vh-8rem)]",
          )}
        >
          {children}
        </div>
        {footer ? (
          <div className="flex justify-end gap-2 border-t border-slate-100 px-5 py-3 dark:border-slate-800">
            {footer}
          </div>
        ) : null}
      </div>
    </div>
  );
}

// --- Resultados de la búsqueda en internet (Open Food Facts) ---

const fmtValor = (v, decimales = 1) =>
  v === null || v === undefined ? "—" : Number(v).toFixed(decimales).replace(/\.0$/, "");

/**
 * Opciones encontradas en internet. Cada una muestra sus valores por 100 g/ml
 * y su fuente; el usuario elige cuál usar.
 */
export function ListaCandidatos({ candidatos, onElegir, accion = "Guardar", hechos = [], ocupado = null }) {
  return (
    <ul className="space-y-2">
      {candidatos.map((c, i) => {
        const clave = `${c.codigo || c.nombre}-${i}`;
        const hecho = hechos.includes(clave);
        const extras = NUTRIENTES_EXTRA.filter((n) => conocido(c[n.por100]));
        return (
          <li
            key={clave}
            className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-100/80 px-3 py-2.5 dark:bg-slate-950/60"
          >
            <div className="min-w-0 flex-1">
              <p className="flex min-w-0 items-center gap-2 text-sm font-semibold text-slate-800 dark:text-slate-100">
                <span className="truncate">
                  {c.nombre}
                  {c.marca ? (
                    <span className="font-normal text-slate-500 dark:text-slate-400"> · {c.marca}</span>
                  ) : null}
                </span>
                <Pill
                  tone={c.confianza === "web" ? "amber" : c.fuente?.startsWith("USDA") ? "brand" : "slate"}
                  className="shrink-0 !px-2 !py-0.5 text-[10px]"
                >
                  {c.confianza === "web" ? `Web · ${c.fuente}` : c.fuente?.startsWith("USDA") ? "USDA" : c.fuente}
                </Pill>
              </p>
              {c.nombre_es && c.nombre_es !== c.nombre ? (
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Se guardará como «{c.nombre_es}»
                </p>
              ) : null}
              <p className="mt-0.5 text-xs tabular-nums text-slate-500 dark:text-slate-400">
                <span className="font-semibold text-slate-700 dark:text-slate-200">
                  {fmtValor(c.kcal_por_100, 0)} kcal
                </span>{" "}
                · P {fmtValor(c.proteina_g_por_100)} · G {fmtValor(c.grasa_g_por_100)} · C{" "}
                {fmtValor(c.carbo_g_por_100)} — por 100 {c.unidad_base === "ml" ? "ml" : "g"}
              </p>
              {extras.length ? (
                <p className="text-[11px] tabular-nums text-slate-500 dark:text-slate-400">
                  {extras.map((n) => `${n.etiqueta} ${cantidadDe(c[n.por100], n.unidad)}`).join(" · ")}
                </p>
              ) : null}
              {c.evidencia ? (
                <blockquote className="mt-1.5 rounded-lg bg-amber-50 px-2 py-1 text-[11px] italic text-slate-700 dark:bg-amber-400/[0.07] dark:text-slate-300">
                  “{c.evidencia}”
                </blockquote>
              ) : null}
              {c.avisos?.length ? (
                <ul className="mt-1 space-y-0.5 text-[11px] text-amber-800 dark:text-amber-200">
                  {c.avisos.map((a) => (
                    <li key={a} className="flex items-start gap-1">
                      <Icon name="alerta" size={12} className="mt-0.5 shrink-0" />
                      {a}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
            {c.url ? (
              <a
                href={c.url}
                target="_blank"
                rel="noreferrer"
                className="text-xs font-semibold text-slate-500 underline-offset-2 hover:text-brand-700 hover:underline dark:text-slate-400 dark:hover:text-brand-300"
              >
                Ver fuente
              </a>
            ) : null}
            <button
              type="button"
              className={hecho ? "btn-ghost" : "btn-primary"}
              onClick={() => onElegir(c, clave)}
              disabled={hecho || ocupado === clave}
              aria-label={`${accion} ${c.nombre}${c.marca ? ` de ${c.marca}` : ""}`}
            >
              {ocupado === clave ? <Spinner /> : <Icon name="check" size={15} />}
              {hecho ? "Guardado" : accion}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Avisos por fuente (USDA sin traducción, una fuente caída…) y el botón para
 * ampliar la búsqueda a la web, que solo se ofrece si está configurada.
 */
export function PieBusqueda({ resultado, onBuscarWeb, buscandoWeb = false }) {
  if (!resultado) return null;
  const { avisos = [], web_disponible: webDisponible, web_usada: webUsada } = resultado;
  return (
    <div className="space-y-2">
      {avisos.length ? (
        <ul className="space-y-1 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-100">
          {avisos.map((a) => (
            <li key={a} className="flex items-start gap-1.5">
              <Icon name="alerta" size={13} className="mt-0.5 shrink-0" />
              {a}
            </li>
          ))}
        </ul>
      ) : null}
      {!webUsada && onBuscarWeb ? (
        webDisponible ? (
          <button type="button" className="btn-ghost" onClick={onBuscarWeb} disabled={buscandoWeb}>
            {buscandoWeb ? <Spinner /> : <Icon name="search" size={15} />}
            Buscar también en la web
          </button>
        ) : (
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            ¿No está? Para buscar en la web configura tu clave gratuita de Tavily
            en Configuración → Búsqueda.
          </p>
        )
      ) : null}
    </div>
  );
}

// --- Confirmaciones con el estilo de la app (reemplazan window.confirm) ---

const ConfirmarContexto = createContext(null);

/**
 * Proveedor de confirmaciones. Envuelve la app una sola vez.
 *
 * Uso: const confirmar = useConfirmar();
 *      if (!(await confirmar({ titulo, mensaje, detalle, accion, peligro }))) return;
 */
export function ConfirmarProvider({ children }) {
  const [peticion, setPeticion] = useState(null);
  const mensajeId = useId();

  const confirmar = useCallback(
    (opciones) =>
      new Promise((resolver) => {
        setPeticion({ ...opciones, resolver });
      }),
    [],
  );

  const responder = (valor) => {
    peticion?.resolver(valor);
    setPeticion(null);
  };

  const peligro = peticion?.peligro ?? false;

  return (
    <ConfirmarContexto.Provider value={confirmar}>
      {children}
      <Modal
        open={Boolean(peticion)}
        title={peticion?.titulo || "¿Confirmas?"}
        onClose={() => responder(false)}
        compact
        role="alertdialog"
        describedBy={mensajeId}
        footer={
          <>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => responder(false)}
              data-autofocus={peligro ? "" : undefined}
            >
              {peticion?.cancelar || "Cancelar"}
            </button>
            <button
              type="button"
              className={peligro ? "btn-danger" : "btn-primary"}
              onClick={() => responder(true)}
              data-autofocus={peligro ? undefined : ""}
            >
              {peligro ? <Icon name="trash" size={16} /> : <Icon name="check" size={16} />}
              {peticion?.accion || "Confirmar"}
            </button>
          </>
        }
      >
        <div id={mensajeId} className="space-y-3 text-sm text-slate-600 dark:text-slate-300">
          {peticion?.mensaje ? (
            <p className="whitespace-pre-line">{peticion.mensaje}</p>
          ) : null}
          {peticion?.detalle?.length ? (
            <ul className="max-h-48 space-y-1 overflow-y-auto rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-600 dark:bg-slate-800/60 dark:text-slate-300">
              {peticion.detalle.map((linea, i) => (
                <li key={i}>{linea}</li>
              ))}
            </ul>
          ) : null}
          {peticion?.aviso ? (
            <p className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-100">
              <Icon name="alerta" size={15} className="mt-0.5 shrink-0" />
              {peticion.aviso}
            </p>
          ) : null}
        </div>
      </Modal>
    </ConfirmarContexto.Provider>
  );
}

export function useConfirmar() {
  const confirmar = useContext(ConfirmarContexto);
  if (!confirmar) {
    throw new Error("useConfirmar debe usarse dentro de <ConfirmarProvider>.");
  }
  return confirmar;
}

export function Toast({ toast, onClose }) {
  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(onClose, 4200);
    return () => clearTimeout(t);
  }, [toast, onClose]);
  if (!toast) return null;
  const tones = {
    ok: "bg-slate-950 text-white dark:bg-slate-800 [&>svg]:text-brand-300",
    error: "bg-rose-700 text-white",
    info: "bg-slate-950 text-white dark:bg-slate-800",
  };
  return (
    <div className="pointer-events-none fixed bottom-5 right-5 z-[60] w-full max-w-sm px-4 sm:px-0">
      <div
        className={cx(
          "pointer-events-auto flex animate-fade-up items-start gap-2 rounded-xl px-4 py-3 text-sm shadow-pop",
          tones[toast.type] || tones.info,
        )}
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        <Icon
          name={toast.type === "error" ? "alerta" : toast.type === "info" ? "info" : "check"}
          size={18}
          className="mt-0.5 shrink-0"
        />
        <p className="flex-1">{toast.message}</p>
        <button
          type="button"
          onClick={onClose}
          aria-label="Cerrar aviso"
          className="rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-400"
        >
          <Icon name="x" size={16} />
        </button>
      </div>
    </div>
  );
}

export function SectionHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-extrabold text-slate-900 dark:text-white">
          {title}
        </h1>
        {subtitle ? (
          <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
            {subtitle}
          </p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}
