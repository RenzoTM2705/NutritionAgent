import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "../api.js";
import { cx } from "../utils.js";
import { Field, Icon, Spinner, useConfirmar } from "../ui.jsx";
import AjustesBusqueda from "./AjustesBusqueda.jsx";
import AjustesExtensiones from "./AjustesExtensiones.jsx";
import paquete from "../../package.json";

const TABS = [
  { id: "perfil", label: "Perfil", icon: "usuario", grupo: "Tú" },
  { id: "objetivos", label: "Objetivos", icon: "objetivo", grupo: "Tú" },
  { id: "actividad", label: "Actividad", icon: "actividad", grupo: "Tú" },
  { id: "ia", label: "Inteligencia artificial", icon: "cerebro", grupo: "Agente" },
  { id: "busqueda", label: "Búsqueda en internet", icon: "mundo", grupo: "Agente" },
  { id: "extensiones", label: "Extensiones", icon: "pieza", grupo: "Agente" },
  { id: "apariencia", label: "Apariencia", icon: "paleta", grupo: "App" },
  { id: "datos", label: "Datos y reportes", icon: "datos", grupo: "App" },
  { id: "acerca", label: "Acerca de", icon: "info", grupo: "App" },
];

const BANNER = `${import.meta.env.BASE_URL}brand/banner.png`;

const SEXOS = [
  { value: "no_especificado", label: "No especificado" },
  { value: "masculino", label: "Masculino" },
  { value: "femenino", label: "Femenino" },
  { value: "otro", label: "Otro" },
];

const OBJETIVOS = [
  { value: "mantenimiento", label: "Mantenimiento" },
  { value: "perdida_grasa", label: "Pérdida de grasa" },
  { value: "ganancia_muscular", label: "Ganancia muscular" },
  { value: "otro", label: "Otro" },
];

const TEMAS = [
  { value: "sistema", label: "Sistema" },
  { value: "claro", label: "Claro" },
  { value: "oscuro", label: "Oscuro" },
];

const VACIO_PERFIL = {
  nombre: "",
  edad: "",
  peso_kg: "",
  altura_cm: "",
  sexo: "no_especificado",
  objetivo: "mantenimiento",
};

const VACIO_OBJETIVOS = {
  peso_objetivo_kg: "",
  kcal_diarias: "",
  proteina_g: "",
  grasa_g: "",
  carbohidratos_g: "",
};

const VACIO_ACTIVIDAD = {
  tipo_trabajo: "",
  horas_actividad_laboral: "",
  tiempo_de_pie_h: "",
  movimiento_durante_trabajo: "",
  frecuencia_gimnasio_semanal: "",
  tipo_entrenamiento: "",
  pasos_diarios_promedio: "",
  otros_deportes: "",
};

function numOrNull(v) {
  if (v === "" || v === null || v === undefined) return null;
  const n = Number(String(v).replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

function intOrNull(v) {
  const n = numOrNull(v);
  return n === null ? null : Math.round(n);
}

function textoONull(v) {
  const t = String(v ?? "").trim();
  return t ? t : null;
}

export default function Ajustes({
  refreshKey,
  notify,
  onSettingsSaved,
  tema,
  setTema,
  seccion,
}) {
  const [tab, setTab] = useState(seccion || "perfil");

  useEffect(() => {
    if (seccion) setTab(seccion);
  }, [seccion]);
  const [cargando, setCargando] = useState(true);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");

  const [cfg, setCfg] = useState(null);
  const [perfil, setPerfil] = useState(VACIO_PERFIL);
  const [objetivos, setObjetivos] = useState(VACIO_OBJETIVOS);
  const [actividad, setActividad] = useState(VACIO_ACTIVIDAD);

  const [apiKey, setApiKey] = useState("");
  const [modelos, setModelos] = useState([]);
  // Resultado de probar cada modelo remoto: "ok", "pago", "cuota" o "error".
  const [estadoModelos, setEstadoModelos] = useState({});
  const [verificando, setVerificando] = useState(null);
  const [probando, setProbando] = useState(false);
  const [detectando, setDetectando] = useState(false);
  const [deteccion, setDeteccion] = useState(null);
  const [estadoIA, setEstadoIA] = useState(null);
  const confirmar = useConfirmar();
  const pruebaId = useRef(0);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError("");
    try {
      const [ajustes, p, o, a] = await Promise.all([
        call("ajustes"),
        call("perfil"),
        call("objetivos"),
        call("actividad"),
      ]);
      setCfg(ajustes);
      setPerfil(
        p
          ? {
              nombre: p.nombre || "",
              edad: p.edad ?? "",
              peso_kg: p.peso_kg ?? "",
              altura_cm: p.altura_cm ?? "",
              sexo: p.sexo || "no_especificado",
              objetivo: p.objetivo || "mantenimiento",
            }
          : VACIO_PERFIL,
      );
      setObjetivos(
        o
          ? {
              peso_objetivo_kg: o.peso_objetivo_kg ?? "",
              kcal_diarias: o.kcal_diarias ?? "",
              proteina_g: o.proteina_g ?? "",
              grasa_g: o.grasa_g ?? "",
              carbohidratos_g: o.carbohidratos_g ?? "",
            }
          : VACIO_OBJETIVOS,
      );
      setActividad(
        a
          ? {
              tipo_trabajo: a.tipo_trabajo || "",
              horas_actividad_laboral: a.horas_actividad_laboral ?? "",
              tiempo_de_pie_h: a.tiempo_de_pie_h ?? "",
              movimiento_durante_trabajo: a.movimiento_durante_trabajo || "",
              frecuencia_gimnasio_semanal: a.frecuencia_gimnasio_semanal ?? "",
              tipo_entrenamiento: a.tipo_entrenamiento || "",
              pasos_diarios_promedio: a.pasos_diarios_promedio ?? "",
              otros_deportes: a.otros_deportes || "",
            }
          : VACIO_ACTIVIDAD,
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar, refreshKey]);

  // La prueba del proveedor puede tardar (o quedar colgada si la red falla);
  // se hace aparte para que Ajustes se abra de inmediato.
  const refrescarEstadoIA = useCallback(() => {
    const id = ++pruebaId.current;
    call("probar_proveedor")
      .then((estado) => {
        if (id === pruebaId.current) setEstadoIA(estado);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    refrescarEstadoIA();
    return () => {
      pruebaId.current += 1;
    };
  }, [refreshKey, refrescarEstadoIA]);

  const setProv = (campo, valor) =>
    setCfg((c) => ({ ...c, [campo]: valor }));

  const setCampo = (grupo, campo, valor) => {
    const setters = {
      ollama: () => setProv("ollama", { ...cfg.ollama, [campo]: valor }),
      openai: () => setProv("openai", { ...cfg.openai, [campo]: valor }),
    };
    setters[grupo]?.();
  };

  const payloadIA = (config) => ({
    proveedor: config.proveedor,
    ollama: {
      ...config.ollama,
      temperature: Number(config.ollama.temperature) || 0,
      num_ctx: intOrNull(config.ollama.num_ctx) || 4096,
      timeout_s: Number(config.ollama.timeout_s) || 120,
    },
    openai: {
      ...config.openai,
      temperature: Number(config.openai.temperature) || 0,
      max_tokens: Math.max(intOrNull(config.openai.max_tokens) ?? 2048, 2048),
      timeout_s: Number(config.openai.timeout_s) || 120,
    },
    tema: config.tema || "sistema",
    columnas_alimentos: config.columnas_alimentos || [],
    carpeta_datos: config.carpeta_datos || null,
    aviso_privacidad_aceptado: Boolean(config.aviso_privacidad_aceptado),
  });

  const guardarConfigIA = async (config, { silencioso = false } = {}) => {
    setGuardando(true);
    try {
      await call("guardar_ajustes", payloadIA(config));
      if (!silencioso) notify("Ajustes de IA guardados");
      await onSettingsSaved?.();
      await cargar();
      return true;
    } catch (e) {
      notify(e.message, "error");
      return false;
    } finally {
      setGuardando(false);
    }
  };

  const guardarIA = async () => {
    const guardado = await guardarConfigIA(cfg);
    // Una clave pegada y conectada antes de aceptar el aviso se guarda ahora,
    // junto con la URL de su proveedor.
    const clave = apiKey.trim();
    if (guardado && clave && cfg.proveedor === "openai_compatible") {
      try {
        await call("guardar_api_key", clave);
        setApiKey("");
        setCfg((c) => ({ ...c, api_key_configurada: true }));
      } catch (e) {
        notify(e.message, "error");
      }
    }
  };

  const guardarPerfil = async (e) => {
    e?.preventDefault?.();
    setGuardando(true);
    try {
      const payload = {
        nombre: textoONull(perfil.nombre),
        edad: intOrNull(perfil.edad),
        peso_kg: numOrNull(perfil.peso_kg),
        altura_cm: numOrNull(perfil.altura_cm),
        sexo: perfil.sexo,
        unidad_peso: "kg",
        unidad_altura: "cm",
        objetivo: perfil.objetivo,
      };
      if (!payload.edad || !payload.peso_kg || !payload.altura_cm)
        throw new Error("Completa edad, peso y altura.");
      await call("guardar_perfil", payload);
      notify("Perfil guardado");
      await onSettingsSaved?.();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const guardarObjetivos = async (e) => {
    e?.preventDefault?.();
    setGuardando(true);
    try {
      await call("guardar_objetivos", {
        peso_objetivo_kg: numOrNull(objetivos.peso_objetivo_kg),
        kcal_diarias: numOrNull(objetivos.kcal_diarias),
        proteina_g: numOrNull(objetivos.proteina_g),
        grasa_g: numOrNull(objetivos.grasa_g),
        carbohidratos_g: numOrNull(objetivos.carbohidratos_g),
      });
      notify("Objetivos guardados");
      await onSettingsSaved?.();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const guardarActividad = async (e) => {
    e?.preventDefault?.();
    setGuardando(true);
    try {
      await call("guardar_actividad", {
        tipo_trabajo: textoONull(actividad.tipo_trabajo),
        horas_actividad_laboral: numOrNull(actividad.horas_actividad_laboral),
        tiempo_de_pie_h: numOrNull(actividad.tiempo_de_pie_h),
        movimiento_durante_trabajo: textoONull(
          actividad.movimiento_durante_trabajo,
        ),
        frecuencia_gimnasio_semanal: intOrNull(
          actividad.frecuencia_gimnasio_semanal,
        ),
        tipo_entrenamiento: textoONull(actividad.tipo_entrenamiento),
        pasos_diarios_promedio: intOrNull(actividad.pasos_diarios_promedio),
        otros_deportes: textoONull(actividad.otros_deportes),
      });
      notify("Actividad habitual guardada");
      await onSettingsSaved?.();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  const cambiarSugerencias = async () => {
    const nuevo = cfg.sugerencias_proactivas === false;
    setCfg((c) => ({ ...c, sugerencias_proactivas: nuevo }));
    try {
      await call("guardar_sugerencias_proactivas", nuevo);
      notify(nuevo ? "Sugerencias activadas" : "Sugerencias desactivadas", "info");
    } catch (e) {
      setCfg((c) => ({ ...c, sugerencias_proactivas: !nuevo }));
      notify(e.message, "error");
    }
  };

  const cambiarTema = async (nuevo) => {
    const anterior = tema;
    setTema(nuevo);
    try {
      const actual = await call("ajustes");
      await call("guardar_ajustes", {
        proveedor: actual.proveedor,
        ollama: actual.ollama,
        openai: actual.openai,
        tema: nuevo,
        columnas_alimentos: actual.columnas_alimentos,
        carpeta_datos: actual.carpeta_datos,
        aviso_privacidad_aceptado: actual.aviso_privacidad_aceptado,
      });
      setCfg((c) => ({ ...c, tema: nuevo }));
      notify("Tema actualizado", "info");
    } catch (e) {
      setTema(anterior);
      notify(e.message, "error");
    }
  };

  const borrarClave = async () => {
    const ok = await confirmar({
      titulo: "Borrar API Key",
      mensaje:
        "Se eliminará la clave del Administrador de credenciales de Windows. El asistente remoto dejará de funcionar hasta que pegues otra.",
      accion: "Borrar clave",
      peligro: true,
    });
    if (!ok) return;
    try {
      await call("borrar_api_key");
      setCfg((c) => ({ ...c, api_key_configurada: false }));
      notify("API Key borrada", "info");
      await cargar();
      refrescarEstadoIA();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const overridesPrueba = () => {
    const base = {
      proveedor: cfg.proveedor,
      ollama: {
        ...cfg.ollama,
        temperature: Number(cfg.ollama.temperature) || 0,
        num_ctx: intOrNull(cfg.ollama.num_ctx) || 4096,
        timeout_s: Number(cfg.ollama.timeout_s) || 120,
      },
      openai: {
        ...cfg.openai,
        temperature: Number(cfg.openai.temperature) || 0,
        max_tokens: Math.max(intOrNull(cfg.openai.max_tokens) ?? 2048, 2048),
        timeout_s: Number(cfg.openai.timeout_s) || 120,
      },
    };
    if (apiKey.trim()) base.api_key = apiKey.trim();
    return base;
  };

  const probar = async () => {
    setProbando(true);
    try {
      const id = ++pruebaId.current;
      const estado = await call("probar_proveedor", overridesPrueba());
      if (id === pruebaId.current) setEstadoIA(estado);
      if (estado.modelo && (estado.de_pago || estado.disponible)) {
        setEstadoModelos((e) => ({ ...e, [estado.modelo]: estado.de_pago ? "pago" : "ok" }));
      }
      if (estado.disponible) {
        notify(`Proveedor disponible (${estado.modelo})`);
      } else {
        notify(estado.error || "El proveedor no responde.", "error");
      }
    } catch (e) {
      notify(e.message, "error");
    } finally {
      setProbando(false);
    }
  };

  const cargarModelos = async () => {
    try {
      const lista = await call("listar_modelos", overridesPrueba());
      setModelos(lista || []);
      if (!lista?.length) notify("No se encontraron modelos.", "info");
    } catch (e) {
      notify(e.message, "error");
    }
  };

  // En proveedores remotos se prueba el modelo al elegirlo: los de pago
  // aparecen en la lista igual que los gratuitos y solo fallan al usarlos.
  const elegirModelo = async (modelo) => {
    const grupo = cfg.proveedor === "ollama" ? "ollama" : "openai";
    setCampo(grupo, "model", modelo);
    if (grupo !== "openai") {
      notify(`Modelo seleccionado: ${modelo}. Guarda los ajustes.`, "info");
      return;
    }
    setVerificando(modelo);
    try {
      const r = await call("verificar_modelo", modelo, {
        ...overridesPrueba(),
        openai: { ...overridesPrueba().openai, model: modelo },
      });
      setEstadoModelos((e) => ({ ...e, [modelo]: r.ok ? "ok" : r.de_pago ? "pago" : r.cuota ? "cuota" : "error" }));
      if (r.ok) notify(`«${modelo}» responde con tu clave. Guarda los ajustes.`);
      else notify(r.error, "error");
    } catch (e) {
      notify(e.message, "error");
    } finally {
      setVerificando(null);
    }
  };

  const conectar = async () => {
    const clave = apiKey.trim();
    if (!clave && !cfg.api_key_configurada) {
      notify("Pega tu API Key para conectar.", "error");
      return;
    }
    setDetectando(true);
    try {
      const data = await call("detectar_conexion", clave, {
        proveedor: "openai_compatible",
        openai: { ...cfg.openai },
      });
      const nueva = {
        ...cfg,
        proveedor: "openai_compatible",
        openai: {
          ...cfg.openai,
          base_url: data.base_url,
          model: data.modelo || cfg.openai.model,
          requiere_api_key: true,
        },
      };
      setCfg(nueva);
      setModelos(data.modelos || []);
      setEstadoModelos({});
      setDeteccion(data);
      setEstadoIA({
        proveedor: "openai_compatible",
        modelo: nueva.openai.model,
        disponible: true,
        error: null,
      });

      const resumen = data.modelos?.length
        ? `${data.nombre} · ${data.modelos.length} modelos`
        : data.nombre;

      // La clave y la URL de su proveedor se guardan juntas: una clave de
      // Google con la URL de OpenRouter guardada da 401 en el chat.
      if (!nueva.aviso_privacidad_aceptado) {
        if (clave) setApiKey(clave);
        notify(
          `Conectado con ${resumen}. Acepta el aviso de privacidad y guarda.`,
          "info",
        );
        return;
      }
      if (clave) {
        await call("guardar_api_key", clave);
        setApiKey("");
        setCfg((c) => ({ ...c, api_key_configurada: true }));
      }
      const guardado = await guardarConfigIA(nueva, { silencioso: true });
      if (!guardado) return;
      if (data.aviso) notify(data.aviso, "info");

      // El modelo elegido automáticamente también puede ser de pago.
      if (nueva.openai.model && data.modelos?.length) {
        const v = await call("verificar_modelo", nueva.openai.model, {
          proveedor: "openai_compatible",
          openai: nueva.openai,
        });
        setEstadoModelos({ [nueva.openai.model]: v.ok ? "ok" : v.de_pago ? "pago" : v.cuota ? "cuota" : "error" });
        if (!v.ok) {
          setEstadoIA({ proveedor: "openai_compatible", modelo: nueva.openai.model, disponible: false, error: v.error });
          notify(`Conectado y guardado: ${resumen}. Pero ${v.error} Elige otro modelo en la lista.`, "error");
          return;
        }
      }
      notify(`Conectado y guardado: ${resumen}`);
    } catch (e) {
      notify(e.message, "error");
    } finally {
      setDetectando(false);
    }
  };

  if (cargando || !cfg) {
    return (
      <div className="flex items-center justify-center py-20 text-slate-500 dark:text-slate-400">
        <Spinner className="mr-2 text-brand-500" /> Cargando ajustes…
      </div>
    );
  }

  const esRemoto = cfg.proveedor === "openai_compatible";
  const modeloActual =
    cfg.proveedor === "ollama" ? cfg.ollama.model : cfg.openai.model;

  const moverTab = (e) => {
    const ids = TABS.map((t) => t.id);
    const i = ids.indexOf(tab);
    let j = null;
    if (e.key === "ArrowDown") j = (i + 1) % ids.length;
    else if (e.key === "ArrowUp") j = (i - 1 + ids.length) % ids.length;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = ids.length - 1;
    if (j === null) return;
    e.preventDefault();
    setTab(ids[j]);
    document.getElementById(`tab-${ids[j]}`)?.focus();
  };

  const grupos = [...new Set(TABS.map((t) => t.grupo))];

  return (
    <div className="h-full overflow-y-auto">
    <div className="mx-auto grid max-w-6xl gap-8 px-6 pb-12 pt-6 md:grid-cols-[220px_1fr]">
      <div>
        <h1 className="font-display text-[28px] font-extrabold leading-tight text-slate-950 dark:text-white">
          Configuración
        </h1>
        <div
          className="mt-6 space-y-5 md:sticky md:top-6"
          role="tablist"
          aria-orientation="vertical"
          aria-label="Secciones de configuración"
        >
          {grupos.map((g) => (
            <div key={g} className="space-y-0.5">
              <p className="px-3 pb-1 text-xs font-semibold text-slate-500 dark:text-slate-500">{g}</p>
              {TABS.filter((t) => t.grupo === g).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  id={`tab-${t.id}`}
                  aria-selected={tab === t.id}
                  aria-controls="panel-ajustes"
                  tabIndex={tab === t.id ? 0 : -1}
                  onKeyDown={moverTab}
                  onClick={() => setTab(t.id)}
                  className={cx(
                    "flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60",
                    tab === t.id
                      ? "bg-white text-slate-950 shadow-card dark:bg-slate-900 dark:text-white dark:shadow-none"
                      : "text-slate-600 hover:bg-slate-200/50 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-900/60 dark:hover:text-white",
                  )}
                >
                  <Icon
                    name={t.icon}
                    size={17}
                    className={tab === t.id ? "text-brand-600 dark:text-brand-300" : ""}
                  />
                  {t.label}
                </button>
              ))}
            </div>
          ))}
        </div>
      </div>

      <div className="min-w-0 md:pt-[52px]">
      <h2 className="mb-4 font-display text-xl font-extrabold text-slate-900 dark:text-white">
        {TABS.find((t) => t.id === tab)?.label}
      </h2>
      {error ? (
        <div className="mb-4 rounded-2xl bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-200">
          {error}
        </div>
      ) : null}

      <div
        id="panel-ajustes"
        role="tabpanel"
        aria-labelledby={`tab-${tab}`}
        tabIndex={-1}
        className="animate-fade-up space-y-4 outline-none"
        key={tab}
      >
      {tab === "ia" ? (
        <div className="space-y-4">
          <div className="card p-5">
            <p className="mb-3 font-display text-base font-extrabold text-slate-900 dark:text-white">
              Proveedor de IA
            </p>
            <div className="grid gap-3 sm:grid-cols-3">
              {Object.entries(cfg.proveedores || {}).map(([clave, label]) => (
                <button
                  key={clave}
                  type="button"
                  aria-pressed={cfg.proveedor === clave}
                  onClick={() => setProv("proveedor", clave)}
                  className={cx(
                    "rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50",
                    cfg.proveedor === clave
                      ? "border-brand-500 bg-brand-50 dark:border-brand-300/60 dark:bg-brand-300/10"
                      : "border-slate-200 hover:border-slate-300 dark:border-slate-700 dark:hover:border-slate-600",
                  )}
                >
                  <p className="text-sm font-semibold text-slate-800 dark:text-white">
                    {label}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                    {clave === "ollama"
                      ? "Modelos locales en tu PC"
                      : clave === "openai_compatible"
                        ? "OpenAI, OpenRouter, NVIDIA, Groq…"
                        : "Sin asistente; solo registros"}
                  </p>
                </button>
              ))}
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                className="btn-ghost"
                onClick={probar}
                disabled={probando}
              >
                {probando ? <Spinner /> : <Icon name="refresh" size={16} />}
                Probar conexión
              </button>
              {estadoIA ? (
                <span
                  className={cx(
                    "text-xs font-semibold",
                    estadoIA.disponible
                      ? "text-brand-700 dark:text-brand-300"
                      : "text-red-600 dark:text-red-400",
                  )}
                >
                  {estadoIA.disponible
                    ? `Disponible · ${estadoIA.modelo}`
                    : estadoIA.error || "No disponible"}
                </span>
              ) : null}
            </div>
          </div>

          {cfg.proveedor === "ollama" ? (
            <div className="card p-5">
              <p className="mb-3 font-display text-base font-extrabold text-slate-900 dark:text-white">
                Ollama (local)
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Servidor">
                  <input
                    className="input"
                    value={cfg.ollama.host}
                    onChange={(e) => setCampo("ollama", "host", e.target.value)}
                  />
                </Field>
                <Field label="Modelo">
                  <div className="flex gap-2">
                    <input
                      className="input"
                      value={cfg.ollama.model}
                      onChange={(e) =>
                        setCampo("ollama", "model", e.target.value)
                      }
                    />
                    <button
                      type="button"
                      className="btn-ghost shrink-0"
                      onClick={cargarModelos}
                      title="Listar modelos instalados"
                      aria-label="Listar modelos instalados"
                    >
                      <Icon name="refresh" size={16} />
                    </button>
                  </div>
                </Field>
                <Field label="Temperatura">
                  <input
                    type="number"
                    min="0"
                    max="2"
                    step="0.1"
                    className="input"
                    value={cfg.ollama.temperature}
                    onChange={(e) =>
                      setCampo("ollama", "temperature", e.target.value)
                    }
                  />
                </Field>
                <Field label="Contexto (num_ctx)">
                  <input
                    type="number"
                    min="512"
                    step="512"
                    className="input"
                    value={cfg.ollama.num_ctx}
                    onChange={(e) =>
                      setCampo("ollama", "num_ctx", e.target.value)
                    }
                  />
                </Field>
              </div>
            </div>
          ) : null}

          {esRemoto ? (
            <div className="card space-y-4 p-5">
              <div>
                <p className="text-sm font-bold text-slate-800 dark:text-white">
                  Conéctalo con tu API Key
                </p>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Pega la clave y pulsa Conectar. Detectamos el proveedor
                  (OpenAI, OpenRouter, NVIDIA, Groq…) y un modelo disponible.
                  También puedes escribir el modelo a mano.
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 p-3 dark:border-slate-700">
                {cfg.openai.requiere_api_key ? (
                  <>
                    <label
                      htmlFor="api-key"
                      className="mb-2 block text-[13px] font-semibold text-slate-600 dark:text-slate-300"
                    >
                      API Key
                    </label>
                    <div className="flex flex-wrap gap-2">
                      <input
                        id="api-key"
                        type="password"
                        className="input min-w-0 flex-1"
                        value={apiKey}
                        onChange={(e) => setApiKey(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            conectar();
                          }
                        }}
                        placeholder={
                          cfg.api_key_configurada
                            ? "Clave guardada · pega otra para reemplazarla"
                            : "sk-… / sk-or-… / nvapi-… / gsk_…"
                        }
                        autoComplete="off"
                      />
                      <button
                        className="btn-primary"
                        onClick={conectar}
                        disabled={detectando}
                      >
                        {detectando ? <Spinner /> : <Icon name="key" size={16} />}
                        {detectando ? "Conectando…" : "Conectar"}
                      </button>
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      {cfg.api_key_configurada ? (
                        <span className="flex items-center gap-1.5 text-xs font-semibold text-brand-700 dark:text-brand-300">
                          <Icon name="check" size={14} /> Guardada en el
                          sistema
                        </span>
                      ) : null}
                      {deteccion ? (
                        <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">
                          {deteccion.nombre}
                          {deteccion.modelos?.length
                            ? ` · ${deteccion.modelos.length} modelos`
                            : ""}
                        </span>
                      ) : null}
                      {cfg.api_key_configurada ? (
                        <button className="btn-ghost" onClick={borrarClave}>
                          <Icon name="trash" size={14} /> Borrar
                        </button>
                      ) : null}
                    </div>

                    <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                      La clave se guarda en el Administrador de credenciales de
                      Windows, nunca en un archivo de texto.
                      {!cfg.keyring_disponible
                        ? " El llavero no está disponible en este equipo."
                        : ""}
                    </p>
                    {deteccion?.aviso ? (
                      <p className="mt-1 text-xs font-semibold text-amber-600 dark:text-amber-300">
                        {deteccion.aviso}
                      </p>
                    ) : null}
                  </>
                ) : (
                  <p className="text-sm font-semibold text-brand-700 dark:text-brand-300">
                    Este servidor no requiere API Key.
                  </p>
                )}
              </div>

              <Field
                label="Modelo"
                hint="Se rellena al conectar; puedes cambiarlo o escribirlo."
              >
                <div className="flex gap-2">
                  <input
                    className="input"
                    list="modelos-ia"
                    value={cfg.openai.model}
                    onChange={(e) =>
                      setCampo("openai", "model", e.target.value)
                    }
                    placeholder="Se detecta automáticamente"
                  />
                  <datalist id="modelos-ia">
                    {modelos.map((m) => (
                      <option key={m} value={m} />
                    ))}
                  </datalist>
                  <button
                    type="button"
                    className="btn-ghost shrink-0"
                    onClick={cargarModelos}
                    title="Actualizar lista de modelos"
                    aria-label="Actualizar lista de modelos"
                  >
                    <Icon name="refresh" size={16} />
                  </button>
                </div>
              </Field>

              <details className="rounded-xl border border-slate-200 p-3 dark:border-slate-700">
                <summary className="cursor-pointer select-none text-sm font-semibold text-slate-700 dark:text-slate-200">
                  Configuración avanzada
                </summary>
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <Field
                    label="URL base"
                    hint="OpenAI, OpenRouter, NVIDIA, Groq o un servidor local"
                    className="sm:col-span-2"
                  >
                    <input
                      className="input"
                      value={cfg.openai.base_url}
                      onChange={(e) =>
                        setCampo("openai", "base_url", e.target.value)
                      }
                    />
                  </Field>
                  <Field label="Temperatura">
                    <input
                      type="number"
                      min="0"
                      max="2"
                      step="0.1"
                      className="input"
                      value={cfg.openai.temperature}
                      onChange={(e) =>
                        setCampo("openai", "temperature", e.target.value)
                      }
                    />
                  </Field>
                  <Field label="Timeout (s)">
                    <input
                      type="number"
                      min="1"
                      className="input"
                      value={cfg.openai.timeout_s}
                      onChange={(e) =>
                        setCampo("openai", "timeout_s", e.target.value)
                      }
                    />
                  </Field>
                </div>
                <label className="mt-3 flex cursor-pointer items-center gap-2 text-sm font-semibold text-slate-700 dark:text-slate-200">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-brand-600"
                    checked={cfg.openai.requiere_api_key !== false}
                    onChange={(e) =>
                      setCampo(
                        "openai",
                        "requiere_api_key",
                        e.target.checked,
                      )
                    }
                  />
                  Este servidor requiere API Key
                </label>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Desmárcalo para servidores locales sin clave (LM Studio,
                  vLLM, Ollama en <code>/v1</code>).
                </p>
              </details>

              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-200">
                <p className="font-semibold">Aviso de privacidad</p>
                <p className="mt-1">
                  Con un proveedor remoto, tus mensajes, alimentos, recetas y
                  comidas del día se envían fuera de este equipo para que el
                  modelo los interprete. Tu perfil y tus totales no se envían.
                </p>
                <label className="mt-2 flex cursor-pointer items-center gap-2 font-semibold">
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-brand-600"
                    checked={Boolean(cfg.aviso_privacidad_aceptado)}
                    onChange={(e) =>
                      setProv("aviso_privacidad_aceptado", e.target.checked)
                    }
                  />
                  Entiendo y acepto
                </label>
              </div>
            </div>
          ) : null}

          {modelos.length > 0 ? (
            <div className="card p-5">
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="text-sm font-bold text-slate-800 dark:text-white">
                  Modelos detectados
                </p>
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  {modelos.length}
                </span>
              </div>
              <div className="flex max-h-36 flex-wrap gap-1.5 overflow-y-auto">
                {modelos.slice(0, 60).map((m) => {
                  const estadoM = estadoModelos[m];
                  return (
                    <button
                      key={m}
                      onClick={() => elegirModelo(m)}
                      disabled={Boolean(verificando)}
                      title={
                        estadoM === "pago"
                          ? "De pago: tu clave no tiene cuota gratuita para este modelo"
                          : estadoM === "cuota"
                            ? "Límite gratuito superado por ahora"
                            : undefined
                      }
                      className={cx(
                        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold transition disabled:cursor-wait",
                        estadoM === "pago"
                          ? "border-amber-300 text-amber-800 dark:border-amber-500/50 dark:text-amber-200"
                          : m === modeloActual
                            ? "border-brand-500 bg-brand-50 text-brand-800 dark:border-brand-300/60 dark:bg-brand-300/10 dark:text-brand-200"
                            : "border-slate-200 text-slate-600 hover:border-brand-300 dark:border-slate-700 dark:text-slate-300",
                      )}
                    >
                      {verificando === m ? <Spinner className="!h-3 !w-3" /> : null}
                      {m.replace(/^models\//, "")}
                      {estadoM === "pago" ? <span className="text-[10px] uppercase">de pago</span> : null}
                      {estadoM === "ok" ? <Icon name="check" size={12} /> : null}
                    </button>
                  );
                })}
              </div>
              {modelos.length > 60 ? (
                <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                  Mostrando 60 de {modelos.length}. Escribe en el campo Modelo
                  para filtrar.
                </p>
              ) : null}
            </div>
          ) : null}

          <div className="flex justify-end">
            <button className="btn-primary" onClick={guardarIA} disabled={guardando}>
              {guardando ? <Spinner /> : <Icon name="check" size={16} />}
              Guardar ajustes de IA
            </button>
          </div>
        </div>
      ) : null}

      {tab === "busqueda" ? (
        <div className="space-y-4">
          <AjustesBusqueda notify={notify} />
          <div className="card flex items-start justify-between gap-4 p-5">
            <div>
              <p className="font-display text-base font-extrabold text-slate-900 dark:text-white">
                Sugerencias del asistente
              </p>
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                Si te falta más de una cuarta parte de tus calorías del día, el agente propone qué comer con tus
                alimentos y recetas. Después de cada respuesta ofrece hasta tres pasos siguientes. Se calcula en tu
                equipo, sin IA ni internet. Al volver a activarlas reaparecen también las que ocultaste.
              </p>
            </div>
            <button
              type="button"
              role="switch"
              aria-checked={cfg.sugerencias_proactivas !== false}
              aria-label="Sugerencias del asistente"
              onClick={cambiarSugerencias}
              className={cx(
                "relative mt-1 h-6 w-11 shrink-0 rounded-full transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50",
                cfg.sugerencias_proactivas !== false ? "bg-brand-500 dark:bg-brand-300" : "bg-slate-300 dark:bg-slate-700",
              )}
            >
              <span
                className={cx(
                  "absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all dark:bg-slate-950",
                  cfg.sugerencias_proactivas !== false ? "left-[22px]" : "left-0.5",
                )}
              />
            </button>
          </div>
        </div>
      ) : null}

      {tab === "perfil" ? (
        <form className="card space-y-4 p-5" onSubmit={guardarPerfil}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Nombre">
              <input
                className="input"
                value={perfil.nombre}
                onChange={(e) => setPerfil({ ...perfil, nombre: e.target.value })}
              />
            </Field>
            <Field label="Edad">
              <input
                type="number"
                min="1"
                max="120"
                className="input"
                value={perfil.edad}
                onChange={(e) => setPerfil({ ...perfil, edad: e.target.value })}
                required
              />
            </Field>
            <Field label="Peso (kg)">
              <input
                type="number"
                min="1"
                step="0.1"
                className="input"
                value={perfil.peso_kg}
                onChange={(e) =>
                  setPerfil({ ...perfil, peso_kg: e.target.value })
                }
                required
              />
            </Field>
            <Field label="Altura (cm)">
              <input
                type="number"
                min="50"
                step="0.1"
                className="input"
                value={perfil.altura_cm}
                onChange={(e) =>
                  setPerfil({ ...perfil, altura_cm: e.target.value })
                }
                required
              />
            </Field>
            <Field
              label="Sexo"
              hint={
                perfil.sexo === "masculino" || perfil.sexo === "femenino"
                  ? undefined
                  : "Sin sexo masculino o femenino no se puede estimar el gasto energético (Mifflin-St Jeor)."
              }
            >
              <select
                className="input"
                value={perfil.sexo}
                onChange={(e) => setPerfil({ ...perfil, sexo: e.target.value })}
              >
                {SEXOS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Objetivo">
              <select
                className="input"
                value={perfil.objetivo}
                onChange={(e) =>
                  setPerfil({ ...perfil, objetivo: e.target.value })
                }
              >
                {OBJETIVOS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <div className="flex justify-end">
            <button className="btn-primary" type="submit" disabled={guardando}>
              {guardando ? <Spinner /> : <Icon name="check" size={16} />}
              Guardar perfil
            </button>
          </div>
        </form>
      ) : null}

      {tab === "objetivos" ? (
        <form className="card space-y-4 p-5" onSubmit={guardarObjetivos}>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Deja vacío lo que no quieras fijar. Las metas se usan como
            referencia en la pantalla Hoy.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Peso objetivo (kg)">
              <input
                type="number"
                min="1"
                step="0.1"
                className="input"
                value={objetivos.peso_objetivo_kg}
                onChange={(e) =>
                  setObjetivos({ ...objetivos, peso_objetivo_kg: e.target.value })
                }
              />
            </Field>
            <Field label="Calorías diarias">
              <input
                type="number"
                min="0"
                step="10"
                className="input"
                value={objetivos.kcal_diarias}
                onChange={(e) =>
                  setObjetivos({ ...objetivos, kcal_diarias: e.target.value })
                }
              />
            </Field>
            <Field label="Proteína (g)">
              <input
                type="number"
                min="0"
                step="1"
                className="input"
                value={objetivos.proteina_g}
                onChange={(e) =>
                  setObjetivos({ ...objetivos, proteina_g: e.target.value })
                }
              />
            </Field>
            <Field label="Grasa (g)">
              <input
                type="number"
                min="0"
                step="1"
                className="input"
                value={objetivos.grasa_g}
                onChange={(e) =>
                  setObjetivos({ ...objetivos, grasa_g: e.target.value })
                }
              />
            </Field>
            <Field label="Carbohidratos (g)">
              <input
                type="number"
                min="0"
                step="1"
                className="input"
                value={objetivos.carbohidratos_g}
                onChange={(e) =>
                  setObjetivos({
                    ...objetivos,
                    carbohidratos_g: e.target.value,
                  })
                }
              />
            </Field>
          </div>
          <div className="flex justify-end">
            <button className="btn-primary" type="submit" disabled={guardando}>
              {guardando ? <Spinner /> : <Icon name="check" size={16} />}
              Guardar objetivos
            </button>
          </div>
        </form>
      ) : null}

      {tab === "actividad" ? (
        <form className="card space-y-4 p-5" onSubmit={guardarActividad}>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Tu actividad habitual ayuda a estimar el gasto diario cuando un día
            no tiene actividad específica registrada.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Tipo de trabajo">
              <input
                className="input"
                value={actividad.tipo_trabajo}
                onChange={(e) =>
                  setActividad({ ...actividad, tipo_trabajo: e.target.value })
                }
                placeholder="oficina, ventas, campo…"
              />
            </Field>
            <Field label="Horas de actividad laboral">
              <input
                type="number"
                min="0"
                max="24"
                step="0.5"
                className="input"
                value={actividad.horas_actividad_laboral}
                onChange={(e) =>
                  setActividad({
                    ...actividad,
                    horas_actividad_laboral: e.target.value,
                  })
                }
              />
            </Field>
            <Field label="Horas de pie">
              <input
                type="number"
                min="0"
                max="24"
                step="0.5"
                className="input"
                value={actividad.tiempo_de_pie_h}
                onChange={(e) =>
                  setActividad({ ...actividad, tiempo_de_pie_h: e.target.value })
                }
              />
            </Field>
            <Field label="Movimiento durante el trabajo">
              <input
                className="input"
                value={actividad.movimiento_durante_trabajo}
                onChange={(e) =>
                  setActividad({
                    ...actividad,
                    movimiento_durante_trabajo: e.target.value,
                  })
                }
                placeholder="sedentario, ligero, activo…"
              />
            </Field>
            <Field label="Gimnasio por semana">
              <input
                type="number"
                min="0"
                max="14"
                className="input"
                value={actividad.frecuencia_gimnasio_semanal}
                onChange={(e) =>
                  setActividad({
                    ...actividad,
                    frecuencia_gimnasio_semanal: e.target.value,
                  })
                }
              />
            </Field>
            <Field label="Tipo de entrenamiento">
              <input
                className="input"
                value={actividad.tipo_entrenamiento}
                onChange={(e) =>
                  setActividad({
                    ...actividad,
                    tipo_entrenamiento: e.target.value,
                  })
                }
              />
            </Field>
            <Field label="Pasos diarios promedio">
              <input
                type="number"
                min="0"
                step="100"
                className="input"
                value={actividad.pasos_diarios_promedio}
                onChange={(e) =>
                  setActividad({
                    ...actividad,
                    pasos_diarios_promedio: e.target.value,
                  })
                }
              />
            </Field>
            <Field label="Otros deportes">
              <input
                className="input"
                value={actividad.otros_deportes}
                onChange={(e) =>
                  setActividad({ ...actividad, otros_deportes: e.target.value })
                }
              />
            </Field>
          </div>
          <div className="flex justify-end">
            <button className="btn-primary" type="submit" disabled={guardando}>
              {guardando ? <Spinner /> : <Icon name="check" size={16} />}
              Guardar actividad
            </button>
          </div>
        </form>
      ) : null}

      {tab === "apariencia" ? (
        <div className="space-y-4">
          <div className="card p-5">
            <p className="mb-1 font-display text-base font-extrabold text-slate-900 dark:text-white">
              Tema
            </p>
            <p className="mb-4 text-sm text-slate-500 dark:text-slate-400">
              El tema oscuro es el de la marca; el claro es cómodo con mucha luz.
            </p>
            <div className="flex flex-wrap gap-2">
              {TEMAS.map((t) => (
                <button
                  key={t.value}
                  type="button"
                  aria-pressed={tema === t.value}
                  onClick={() => cambiarTema(t.value)}
                  className={cx(
                    "rounded-xl border px-3 py-2 text-sm font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50",
                    tema === t.value
                      ? "border-brand-500 bg-brand-50 text-brand-800 dark:border-brand-300/60 dark:bg-brand-300/10 dark:text-brand-200"
                      : "border-slate-200 text-slate-600 hover:border-slate-300 dark:border-slate-700 dark:text-slate-300",
                  )}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

        </div>
      ) : null}

      {tab === "datos" ? (
        <div className="space-y-4">
          <div className="card p-5">
            <p className="mb-2 font-display text-base font-extrabold text-slate-900 dark:text-white">
              Carpeta de datos
            </p>
            <p className="break-all rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-600 dark:bg-slate-800 dark:text-slate-300">
              {cfg.carpeta_datos}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button
                className="btn-ghost"
                onClick={() =>
                  call("abrir_carpeta_datos")
                    .then(() => notify("Carpeta abierta", "info"))
                    .catch((e) => notify(e.message, "error"))
                }
              >
                <Icon name="folder" size={16} /> Abrir carpeta
              </button>
            </div>
            <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
              La bóveda Markdown es la fuente de verdad: tus archivos siguen
              siendo legibles fuera de la app.
            </p>
          </div>

          <div className="card p-5">
            <p className="mb-2 font-display text-base font-extrabold text-slate-900 dark:text-white">
              Reportes
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                className="btn-ghost"
                onClick={() =>
                  call("reporte_diario", null)
                    .then((r) => notify(`Reporte guardado: ${r.archivo}`))
                    .catch((e) => notify(e.message, "error"))
                }
              >
                <Icon name="registro" size={16} /> Diario
              </button>
              <button
                className="btn-ghost"
                onClick={() =>
                  call("reporte_semanal", null)
                    .then((r) => notify(`Reporte guardado: ${r.archivo}`))
                    .catch((e) => notify(e.message, "error"))
                }
              >
                <Icon name="registro" size={16} /> Semanal
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {tab === "extensiones" ? <AjustesExtensiones notify={notify} onSettingsSaved={onSettingsSaved} /> : null}

      {tab === "acerca" ? (
        <div className="card overflow-hidden">
          <div className="bg-slate-950 px-6 py-8">
            <img src={BANNER} alt="NutritionAgent" width="700" height="263" className="mx-auto w-full max-w-md" />
          </div>
          <div className="space-y-3 p-5 text-sm text-slate-600 dark:text-slate-300">
            <p>
              <strong className="text-slate-900 dark:text-white">NutritionAgent {paquete.version}</strong>
              {" · "}Tu agente de nutrición, local y privado.
            </p>
            <p>
              Tus datos viven en tu equipo como Markdown. Los cálculos los hace la
              app, no el modelo; el agente solo interpreta lo que le dices y busca
              en internet cuando se lo pides.
            </p>
          </div>
        </div>
      ) : null}
      </div>
      </div>
    </div>
    </div>
  );
}
