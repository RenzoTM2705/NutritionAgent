import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { call, esperarApi } from "./api.js";
import { cx, fechaLarga, hoyISO } from "./utils.js";
import { Icon, Pill, Spinner, Toast } from "./ui.jsx";
import Hoy from "./views/Hoy.jsx";
import Registro from "./views/Registro.jsx";
import Alimentos from "./views/Alimentos.jsx";
import Recetas from "./views/Recetas.jsx";
import Chat from "./views/Chat.jsx";
import Ajustes from "./views/Ajustes.jsx";
import { useConversacion } from "./useConversacion.js";

// desktop/public/logo.png: misma imagen que assets/nutricionagent.ico.
const LOGO = `${import.meta.env.BASE_URL}logo.png`;

const NAV = [
  { id: "hoy", label: "Hoy", icon: "hoy" },
  { id: "registro", label: "Registro", icon: "registro" },
  { id: "alimentos", label: "Alimentos", icon: "alimentos" },
  { id: "recetas", label: "Recetas", icon: "recetas" },
  { id: "chat", label: "Asistente", icon: "chat" },
  { id: "ajustes", label: "Ajustes", icon: "ajustes" },
];

function EstadoProveedor({ proveedor }) {
  if (!proveedor) return null;
  if (proveedor.proveedor === "ninguno") {
    return <Pill tone="slate">Solo memoria</Pill>;
  }
  if (proveedor.disponible) {
    return (
      <Pill tone="brand" className="min-w-0">
        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" />
        <span className="truncate" title={proveedor.modelo}>
          {proveedor.modelo}
        </span>
      </Pill>
    );
  }
  return (
    <Pill tone="amber" className="max-w-full">
      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
      <span className="truncate">IA sin conexión</span>
    </Pill>
  );
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [bootError, setBootError] = useState("");
  const [view, setView] = useState("hoy");
  const [estado, setEstado] = useState(null);
  const [tema, setTema] = useState("sistema");
  const [refreshKey, setRefreshKey] = useState(0);
  const [toast, setToast] = useState(null);
  const [diaHoy, setDiaHoy] = useState(hoyISO());
  // Último "hoy" que conoció la app; permite detectar el cambio de día.
  const diaSistema = useRef(hoyISO());

  const notify = useCallback((message, type = "ok") => {
    setToast({ message, type, id: Date.now() });
  }, []);

  const recargarEstado = useCallback(async () => {
    try {
      const data = await call("estado");
      setEstado(data);
      setTema(data.tema || "sistema");
    } catch (e) {
      notify(e.message, "error");
    }
  }, [notify]);

  useEffect(() => {
    let cancelado = false;
    esperarApi()
      .then(() => {
        if (!cancelado) setReady(true);
      })
      .catch((e) => {
        if (!cancelado) setBootError(e.message);
      });
    return () => {
      cancelado = true;
    };
  }, []);

  useEffect(() => {
    if (!ready) return;
    recargarEstado();
  }, [ready, recargarEstado]);

  useEffect(() => {
    if (!estado?.fecha_hoy) return;
    const nuevo = estado.fecha_hoy;
    const anterior = diaSistema.current;
    if (nuevo === anterior) return;
    diaSistema.current = nuevo;
    // Si el usuario estaba viendo el "hoy" anterior, lo llevamos al día
    // nuevo; si estaba consultando otra fecha, se respeta.
    setDiaHoy((actual) => (actual === anterior ? nuevo : actual));
  }, [estado?.fecha_hoy]);

  useEffect(() => {
    if (!ready) return undefined;
    const revisar = () => {
      const hoy = hoyISO();
      const anterior = diaSistema.current;
      if (hoy === anterior) return;
      diaSistema.current = hoy;
      setDiaHoy((actual) => (actual === anterior ? hoy : actual));
      setRefreshKey((k) => k + 1);
      recargarEstado();
    };
    const timer = setInterval(revisar, 60_000);
    // También al volver a la ventana, por si estuvo suspendida.
    window.addEventListener("focus", revisar);
    document.addEventListener("visibilitychange", revisar);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", revisar);
      document.removeEventListener("visibilitychange", revisar);
    };
  }, [ready, recargarEstado]);

  useEffect(() => {
    const root = document.documentElement;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const aplicar = () => {
      const oscuro = tema === "oscuro" || (tema === "sistema" && media.matches);
      root.classList.toggle("dark", oscuro);
    };
    aplicar();
    media.addEventListener("change", aplicar);
    return () => media.removeEventListener("change", aplicar);
  }, [tema]);

  const onRefresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
    recargarEstado();
    notify("Datos actualizados", "info");
  }, [notify, recargarEstado]);

  const onSettingsSaved = useCallback(async () => {
    await recargarEstado();
    setRefreshKey((k) => k + 1);
  }, [recargarEstado]);

  // La conversación vive aquí para sobrevivir a los cambios de pestaña.
  const conversacion = useConversacion({
    visible: view === "chat",
    diaHoy,
    notify,
    onRefresh,
  });

  // Clic en el menú lateral: «Hoy» siempre abre el día actual. Las vistas
  // usan onNavigate (setView) y conservan la fecha; por ejemplo, Registro
  // abre en Hoy el día elegido del historial.
  const navegar = useCallback((destino) => {
    if (destino === "hoy") setDiaHoy(hoyISO());
    setView(destino);
  }, []);

  const contenido = useMemo(() => {
    const props = {
      refreshKey,
      notify,
      onRefresh,
      onNavigate: setView,
      diaHoy,
      setDiaHoy,
    };
    switch (view) {
      case "registro":
        return <Registro {...props} />;
      case "alimentos":
        return <Alimentos {...props} />;
      case "recetas":
        return <Recetas {...props} />;
      case "chat":
        return <Chat {...props} conversacion={conversacion} />;
      case "ajustes":
        return <Ajustes {...props} onSettingsSaved={onSettingsSaved} tema={tema} setTema={setTema} />;
      default:
        return <Hoy {...props} />;
    }
  }, [view, refreshKey, notify, onRefresh, diaHoy, setDiaHoy, onSettingsSaved, tema, conversacion]);

  if (!ready) {
    return (
      <div className="flex h-full items-center justify-center bg-slate-100 dark:bg-slate-950">
        <div className="card w-full max-w-md p-8 text-center">
          <img
            src={LOGO}
            alt=""
            width="80"
            height="80"
            className="mx-auto mb-3 h-20 w-20"
          />
          <h1 className="text-lg font-bold text-slate-900 dark:text-white">
            NutricionAgent
          </h1>
          {bootError ? (
            <p className="mt-3 text-sm text-rose-600 dark:text-rose-300">
              {bootError}
            </p>
          ) : (
            <div className="mt-3 flex items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400">
              <Spinner /> Iniciando el backend…
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full overflow-hidden">
      <a
        href="#contenido"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[70] focus:rounded-xl focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-brand-700 focus:shadow-lg focus:outline-none focus:ring-2 focus:ring-brand-500 dark:focus:bg-slate-900 dark:focus:text-brand-200"
      >
        Saltar al contenido
      </a>
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-200 bg-white/80 px-3 py-4 backdrop-blur dark:border-slate-800 dark:bg-slate-900/70">
        <div className="flex items-center gap-3 px-2 pb-5">
          <img
            src={LOGO}
            alt=""
            width="40"
            height="40"
            className="h-10 w-10 shrink-0"
          />
          <div className="min-w-0">
            <p className="truncate text-sm font-bold text-slate-900 dark:text-white">
              NutricionAgent
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Tu nutrición, local y clara
            </p>
          </div>
        </div>

        <nav className="flex-1 space-y-1">
          {NAV.map((item) => {
            const esChat = item.id === "chat";
            const trabajando = esChat && conversacion.enviando;
            const avisar =
              esChat &&
              view !== "chat" &&
              (conversacion.sinLeer || Boolean(conversacion.pendiente));
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => navegar(item.id)}
                aria-current={view === item.id ? "page" : undefined}
                title={
                  trabajando
                    ? "El asistente está respondiendo"
                    : avisar
                      ? "El asistente tiene una respuesta nueva"
                      : undefined
                }
                className={cx(
                  "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50",
                  view === item.id
                    ? "bg-brand-50 text-brand-700 dark:bg-brand-900/30 dark:text-brand-200"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
                )}
              >
                <Icon name={item.icon} size={19} />
                {item.label}
                {trabajando ? (
                  <>
                    <Spinner className="ml-auto text-brand-500" />
                    <span className="sr-only">(respondiendo)</span>
                  </>
                ) : avisar ? (
                  <>
                    <span
                      className="ml-auto h-2 w-2 rounded-full bg-amber-500"
                      aria-hidden="true"
                    />
                    <span className="sr-only">(respuesta nueva)</span>
                  </>
                ) : view === item.id ? (
                  <span
                    className="ml-auto h-1.5 w-1.5 rounded-full bg-brand-500"
                    aria-hidden="true"
                  />
                ) : null}
              </button>
            );
          })}
        </nav>

        <div className="mt-4 space-y-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-3 dark:border-slate-800 dark:bg-slate-950/50">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Proveedor IA
          </p>
          <EstadoProveedor proveedor={estado?.proveedor} />
          <button
            type="button"
            onClick={() => call("abrir_carpeta_datos").then(() => notify("Carpeta abierta", "info")).catch((e) => notify(e.message, "error"))}
            className="flex w-full items-center gap-2 rounded-lg px-1 py-1 text-left text-xs text-slate-500 hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50 dark:text-slate-400 dark:hover:text-brand-300"
            title={estado?.data_dir}
          >
            <Icon name="folder" size={15} />
            <span className="truncate">Abrir carpeta de datos</span>
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white/70 px-6 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-900/60">
          <div className="flex min-w-0 items-center gap-2 text-sm text-slate-500 dark:text-slate-400">
            <Icon name="calendario" size={16} className="shrink-0" />
            <span className="truncate">{fechaLarga(diaHoy)}</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              className="btn-icon h-9 w-9 border border-slate-200 dark:border-slate-700"
              title="Actualizar datos"
              aria-label="Actualizar datos"
            >
              <Icon name="refresh" size={17} />
            </button>
          </div>
        </header>

        <main
          id="contenido"
          tabIndex={-1}
          className="flex-1 overflow-y-auto px-6 py-5 outline-none"
        >
          <div className="mx-auto max-w-6xl animate-fade-up">{contenido}</div>
        </main>
      </div>

      <Toast toast={toast} onClose={() => setToast(null)} />
    </div>
  );
}
