import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { call, esperarApi } from "./api.js";
import { cx, hoyISO } from "./utils.js";
import { Icon, Spinner, Toast } from "./ui.jsx";
import Chat from "./views/Chat.jsx";
import Alimentacion from "./views/Alimentacion.jsx";
import Ajustes from "./views/Ajustes.jsx";
import Salud from "./views/Salud.jsx";
import { useConversacion } from "./useConversacion.js";

const BRAND = `${import.meta.env.BASE_URL}brand`;

const NAV = [
  { id: "chat", label: "Chat", icon: "chat" },
  { id: "alimentacion", label: "Alimentación", icon: "manzana" },
  // Solo aparece con una extensión de salud activa.
  { id: "salud", label: "Salud", icon: "actividad" },
  { id: "configuracion", label: "Configuración", icon: "ajustes" },
];

// Destinos antiguos que las vistas siguen usando con onNavigate.
const ALIAS = {
  hoy: { view: "chat" },
  registro: { view: "chat", historial: true },
  chat: { view: "chat" },
  alimentos: { view: "alimentacion", sub: "alimentos" },
  recetas: { view: "alimentacion", sub: "recetas" },
  importar: { view: "alimentacion", sub: "recetas", importar: true },
  alimentacion: { view: "alimentacion" },
  salud: { view: "salud" },
  ajustes: { view: "configuracion" },
  configuracion: { view: "configuracion" },
};

function EstadoProveedor({ proveedor, onClick }) {
  if (!proveedor) return null;
  const sinIA = proveedor.proveedor === "ninguno";
  const ok = !sinIA && proveedor.disponible;
  const texto = sinIA ? "Solo memoria" : ok ? proveedor.modelo : "IA sin conexión";
  return (
    <button
      type="button"
      onClick={onClick}
      title={`${texto}. Cambiar en Configuración → Inteligencia artificial`}
      className="group flex w-full flex-col items-center gap-1 rounded-xl px-1 py-2 text-[10px] font-semibold text-slate-500 transition hover:bg-slate-300/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 dark:text-slate-400 dark:hover:bg-slate-900"
    >
      <span
        className={cx(
          "h-2 w-2 rounded-full",
          ok
            ? "bg-brand-500 shadow-[0_0_0_3px_rgba(111,242,154,0.18)] dark:bg-brand-300"
            : sinIA
              ? "bg-slate-400"
              : "bg-amber-500",
        )}
        aria-hidden="true"
      />
      <span className="line-clamp-2 max-w-full text-center leading-tight">
        {ok ? "IA lista" : texto}
      </span>
    </button>
  );
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [bootError, setBootError] = useState("");
  const [view, setView] = useState("chat");
  const [subAlimentacion, setSubAlimentacion] = useState("alimentos");
  const [seccionAjustes, setSeccionAjustes] = useState(null);
  const [historialPedido, setHistorialPedido] = useState(0);
  const [importarPedido, setImportarPedido] = useState(0);
  const [estado, setEstado] = useState(null);
  const [tema, setTema] = useState("oscuro");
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
      setTema(data.tema || "oscuro");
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

  // Recarga silenciosa: la usan el chat y las vistas tras guardar algo.
  const onRefresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
    recargarEstado();
  }, [recargarEstado]);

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

  /**
   * Navegación única para el menú y las vistas. Acepta los destinos de la
   * versión anterior («hoy», «recetas», «ajustes»…) y una sección opcional
   * de Configuración: onNavigate("configuracion", "ia").
   */
  const navegar = useCallback((destino, seccion = null) => {
    const a = ALIAS[destino] || { view: destino };
    if (destino === "hoy") setDiaHoy(hoyISO());
    if (a.sub) setSubAlimentacion(a.sub);
    if (a.historial) setHistorialPedido((n) => n + 1);
    if (a.importar) setImportarPedido((n) => n + 1);
    setSeccionAjustes(a.view === "configuracion" ? seccion : null);
    setView(a.view);
  }, []);

  const { setTexto } = conversacion;
  const preguntar = useCallback(
    (texto) => {
      setTexto(texto);
      setView("chat");
    },
    [setTexto],
  );

  const contenido = useMemo(() => {
    const props = {
      refreshKey,
      notify,
      onRefresh,
      onNavigate: navegar,
      diaHoy,
      setDiaHoy,
    };
    switch (view) {
      case "alimentacion":
        return (
          <Alimentacion
            {...props}
            proveedor={estado?.proveedor}
            importarPedido={importarPedido}
            onImportarAbierto={() => setImportarPedido(0)}
            sub={subAlimentacion}
            setSub={setSubAlimentacion}
            preguntar={preguntar}
          />
        );
      case "salud":
        return <Salud {...props} />;
      case "configuracion":
        return (
          <Ajustes
            {...props}
            seccion={seccionAjustes}
            onSettingsSaved={onSettingsSaved}
            tema={tema}
            setTema={setTema}
            estadoApp={estado}
          />
        );
      default:
        return (
          <Chat
            {...props}
            conversacion={conversacion}
            proveedor={estado?.proveedor}
            historialPedido={historialPedido}
          />
        );
    }
  }, [
    view,
    refreshKey,
    notify,
    onRefresh,
    navegar,
    diaHoy,
    subAlimentacion,
    importarPedido,
    preguntar,
    seccionAjustes,
    onSettingsSaved,
    tema,
    estado,
    conversacion,
    historialPedido,
  ]);

  if (!ready) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-6 bg-slate-950 px-6 text-center">
        <img
          src={`${BRAND}/banner.png`}
          alt="NutritionAgent"
          width="700"
          height="263"
          className="w-full max-w-xl"
        />
        {bootError ? (
          <p className="max-w-md text-sm text-rose-300">{bootError}</p>
        ) : (
          <p className="flex items-center gap-2 text-sm text-slate-400">
            <Spinner className="text-brand-300" /> Preparando a tu agente…
          </p>
        )}
      </div>
    );
  }

  const chatOcupado = conversacion.enviando;
  const chatAvisa =
    view !== "chat" && (conversacion.sinLeer || Boolean(conversacion.pendiente));

  return (
    <div className="flex h-full overflow-hidden bg-slate-100 dark:bg-slate-950">
      <a
        href="#contenido"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[70] focus:rounded-xl focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-slate-900 focus:shadow-pop focus:outline-none focus:ring-2 focus:ring-brand-400 dark:focus:bg-slate-900 dark:focus:text-white"
      >
        Saltar al contenido
      </a>

      <aside className="flex w-[104px] shrink-0 flex-col items-center gap-2 bg-slate-200/70 px-2 py-4 dark:bg-[#0B100E]">
        <img
          src={`${BRAND}/icono-128.png`}
          alt="NutritionAgent"
          width="44"
          height="44"
          className="mb-4 h-11 w-11"
        />
        <nav className="flex w-full flex-1 flex-col gap-1" aria-label="Secciones">
          {NAV.filter((item) => item.id !== "salud" || estado?.salud).map((item) => {
            const activo = view === item.id;
            const esChat = item.id === "chat";
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => navegar(item.id)}
                aria-current={activo ? "page" : undefined}
                title={
                  esChat && chatOcupado
                    ? "El agente está respondiendo"
                    : esChat && chatAvisa
                      ? "El agente tiene una respuesta nueva"
                      : item.label
                }
                className={cx(
                  "group relative flex w-full flex-col items-center gap-1 rounded-2xl px-0.5 py-2 text-[11px] font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60",
                  activo
                    ? "text-slate-950 dark:text-white"
                    : "text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white",
                )}
              >
                <span
                  className={cx(
                    "relative flex h-9 w-12 items-center justify-center rounded-xl transition",
                    activo
                      ? "bg-brand-300 text-slate-950"
                      : "group-hover:bg-slate-300/60 dark:group-hover:bg-slate-800",
                  )}
                >
                  <Icon name={item.icon} size={20} />
                  {esChat && chatOcupado ? (
                    <Spinner className="absolute -right-1 -top-1 !h-3 !w-3 border-[1.5px] text-brand-600 dark:text-brand-300" />
                  ) : esChat && chatAvisa ? (
                    <span
                      className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-amber-500 ring-2 ring-slate-200 dark:ring-[#0B100E]"
                      aria-hidden="true"
                    />
                  ) : null}
                </span>
                <span className="max-w-full truncate">{item.label}</span>
                {esChat && (chatOcupado || chatAvisa) ? (
                  <span className="sr-only">
                    {chatOcupado ? "(respondiendo)" : "(respuesta nueva)"}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>
        <EstadoProveedor
          proveedor={estado?.proveedor}
          onClick={() => navegar("configuracion", "ia")}
        />
      </aside>

      <main
        id="contenido"
        tabIndex={-1}
        className="relative flex min-w-0 flex-1 flex-col outline-none"
      >
        {contenido}
      </main>

      <Toast toast={toast} onClose={() => setToast(null)} />
    </div>
  );
}
