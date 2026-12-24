import { useCallback, useEffect, useState } from "react";
import { call } from "../api.js";
import { Field, Icon, Pill, Spinner, useConfirmar } from "../ui.jsx";

const FUENTES = [
  {
    id: "usda",
    titulo: "USDA FoodData Central",
    texto:
      "Alimentos genéricos: arroz, palta, pollo, quinua… Base oficial de dominio público.",
  },
  {
    id: "open_food_facts",
    titulo: "Open Food Facts",
    texto: "Productos envasados con marca y código de barras. Sin clave.",
  },
  {
    id: "web",
    titulo: "Búsqueda web (Tavily)",
    texto:
      "Platos caseros y preparaciones locales. Se usa cuando la pides con «Buscar también en la web», o siempre si es la única fuente activa.",
  },
  {
    id: "literatura",
    titulo: "Literatura médica (Europe PMC y PubMed)",
    texto:
      "Estudios y guías para las preguntas de nutrición y salud del chat. Gratis y sin clave. No se usa para buscar alimentos.",
  },
];

const CLAVES = {
  usda: {
    titulo: "Clave de USDA (opcional)",
    enlace: "https://fdc.nal.usda.gov/api-key-signup",
    textoEnlace: "Conseguir una clave gratuita",
    sinClave:
      "Sin clave se usa la de prueba de USDA (30 consultas por hora). Con tu clave gratuita, 1000 por hora.",
    placeholder: "Pega aquí tu clave de data.gov",
  },
  tavily: {
    titulo: "Clave de Tavily (para la web)",
    enlace: "https://app.tavily.com/home",
    textoEnlace: "Crear una cuenta gratuita",
    sinClave:
      "Gratis hasta 1000 búsquedas al mes, sin tarjeta. Sin clave, la búsqueda web no está disponible.",
    placeholder: "tvly-…",
  },
};

export default function AjustesBusqueda({ notify }) {
  const [estado, setEstado] = useState(null);
  const [error, setError] = useState("");
  const confirmar = useConfirmar();

  const cargar = useCallback(async () => {
    try {
      setEstado(await call("estado_busqueda"));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const alternar = async (id) => {
    const opciones = { ...estado.opciones, [id]: !estado.opciones[id] };
    setEstado((s) => ({ ...s, opciones }));
    try {
      await call("guardar_ajustes_busqueda", opciones);
      await cargar();
    } catch (e) {
      notify(e.message, "error");
      await cargar();
    }
  };

  const vaciarCache = async () => {
    try {
      await call("vaciar_cache_busqueda");
      notify("Búsquedas guardadas borradas", "info");
      await cargar();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  if (error) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
        {error}
      </div>
    );
  }
  if (!estado) {
    return (
      <p className="flex items-center gap-2 py-8 text-sm text-slate-500 dark:text-slate-400">
        <Spinner className="text-brand-500" /> Cargando…
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="card p-4">
        <p className="text-sm font-bold text-slate-800 dark:text-white">
          Fuentes de búsqueda
        </p>
        <p className="mb-3 mt-1 text-xs text-slate-500 dark:text-slate-400">
          Se consultan cuando pulsas «Buscar en internet» en un alimento o se lo
          pides al asistente, y cuando le haces una pregunta. Se envía el nombre
          del alimento o la pregunta, nunca tu perfil ni tus registros.
        </p>
        <ul className="divide-y divide-slate-100 dark:divide-slate-800">
          {FUENTES.map((f) => (
            <li key={f.id} className="flex items-start gap-3 py-3">
              <input
                id={`fuente-${f.id}`}
                type="checkbox"
                className="mt-1 h-4 w-4 accent-brand-600"
                checked={Boolean(estado.opciones[f.id])}
                onChange={() => alternar(f.id)}
              />
              <label htmlFor={`fuente-${f.id}`} className="min-w-0 flex-1 cursor-pointer">
                <span className="block text-sm font-semibold text-slate-800 dark:text-slate-100">
                  {f.titulo}
                </span>
                <span className="block text-xs text-slate-500 dark:text-slate-400">
                  {f.texto}
                </span>
              </label>
            </li>
          ))}
        </ul>
        {estado.opciones.web && !estado.web_disponible && estado.motivo_web ? (
          <p className="mt-2 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-100">
            <Icon name="alerta" size={15} className="mt-0.5 shrink-0" />
            {estado.motivo_web}
          </p>
        ) : null}
        {estado.web_disponible && !estado.web_con_ia ? (
          <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
            Sin proveedor de IA, la búsqueda web lee solo las páginas con el formato
            habitual («350 kcal, 18 g de proteína… por 200 g»). Con IA se leen
            también las demás.
          </p>
        ) : null}
      </div>

      {["usda", "tavily"].map((servicio) => (
        <ClaveServicio
          key={servicio}
          servicio={servicio}
          configurada={estado[`${servicio}_clave`]}
          keyringDisponible={estado.keyring_disponible}
          notify={notify}
          confirmar={confirmar}
          onCambio={cargar}
        />
      ))}

      <div className="card p-4 text-xs text-slate-500 dark:text-slate-400">
        <p className="mb-1 text-sm font-bold text-slate-800 dark:text-white">
          Privacidad y fiabilidad
        </p>
        <p>
          A USDA y Open Food Facts solo se envía el nombre buscado. Tavily recibe
          el nombre o tu pregunta, y Europe PMC y PubMed, unas palabras clave en
          inglés. Si escribes datos de salud en la pregunta, pueden salir con
          ella. Las claves se guardan en el Administrador de credenciales de
          Windows.
        </p>
        <p className="mt-1">
          USDA y Open Food Facts son bases de datos: sus valores se muestran tal
          cual. En la web, la app lee primero las páginas sin IA y, si tienes un
          proveedor, la IA lee las que no entendió; en ambos casos se comprueba
          que cada número aparezca en el texto. Aun así, revisa la cita antes de
          guardar.
        </p>
        <p className="mt-1">
          Al investigar, la app guarda en este equipo las páginas y artículos
          públicos que encontró (30 días los estudios y 7 las páginas) para no
          repetir búsquedas. Tus preguntas no se guardan ahí.
        </p>
        <button
          type="button"
          className="btn-ghost mt-3"
          onClick={vaciarCache}
          disabled={!estado.cache_entradas}
        >
          <Icon name="trash" size={16} />
          {estado.cache_entradas ? `Borrar ${estado.cache_entradas} búsquedas guardadas` : "Sin búsquedas guardadas"}
        </button>
      </div>
    </div>
  );
}

function ClaveServicio({ servicio, configurada, keyringDisponible, notify, confirmar, onCambio }) {
  const cfg = CLAVES[servicio];
  const [clave, setClave] = useState("");
  const [ocupado, setOcupado] = useState(null);

  const guardar = async (e) => {
    e.preventDefault();
    if (!clave.trim()) return;
    setOcupado("guardar");
    try {
      await call("guardar_clave_busqueda", servicio, clave.trim());
      setClave("");
      notify("Clave guardada");
      await onCambio();
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setOcupado(null);
    }
  };

  const borrar = async () => {
    const ok = await confirmar({
      titulo: `Borrar ${cfg.titulo.replace(/ \(.*\)$/, "").toLowerCase()}`,
      mensaje: "Se eliminará la clave del Administrador de credenciales de Windows.",
      accion: "Borrar clave",
      peligro: true,
    });
    if (!ok) return;
    try {
      await call("borrar_clave_busqueda", servicio);
      notify("Clave borrada", "info");
      await onCambio();
    } catch (err) {
      notify(err.message, "error");
    }
  };

  const probar = async () => {
    setOcupado("probar");
    try {
      const r = await call("probar_busqueda", servicio);
      notify(r.mensaje);
    } catch (err) {
      notify(err.message, "error");
    } finally {
      setOcupado(null);
    }
  };

  return (
    <div className="card p-4">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-bold text-slate-800 dark:text-white">{cfg.titulo}</p>
        {configurada ? (
          <Pill tone="brand">Configurada</Pill>
        ) : (
          <Pill tone="slate">{servicio === "usda" ? "Usando la clave de prueba" : "Sin clave"}</Pill>
        )}
      </div>
      <p className="mb-3 text-xs text-slate-500 dark:text-slate-400">
        {cfg.sinClave}{" "}
        <a
          href={cfg.enlace}
          target="_blank"
          rel="noreferrer"
          className="font-semibold text-brand-700 underline-offset-2 hover:underline dark:text-brand-300"
        >
          {cfg.textoEnlace}
        </a>
      </p>
      <form className="flex flex-wrap items-end gap-2" onSubmit={guardar}>
        <div className="min-w-[14rem] flex-1">
          <Field label={configurada ? "Reemplazar clave" : "API Key"}>
            <input
              type="password"
              autoComplete="off"
              className="input"
              value={clave}
              onChange={(e) => setClave(e.target.value)}
              placeholder={cfg.placeholder}
              disabled={!keyringDisponible}
            />
          </Field>
        </div>
        <button
          type="submit"
          className="btn-primary"
          disabled={!clave.trim() || ocupado !== null || !keyringDisponible}
        >
          {ocupado === "guardar" ? <Spinner /> : <Icon name="check" size={16} />}
          Guardar
        </button>
        <button
          type="button"
          className="btn-ghost"
          onClick={probar}
          disabled={ocupado !== null || (servicio === "tavily" && !configurada)}
          title="Hace una búsqueda de prueba (gasta 1 consulta)"
        >
          {ocupado === "probar" ? <Spinner /> : <Icon name="refresh" size={16} />}
          Probar
        </button>
        {configurada ? (
          <button type="button" className="btn-ghost" onClick={borrar} disabled={ocupado !== null}>
            <Icon name="trash" size={16} /> Borrar
          </button>
        ) : null}
      </form>
      {!keyringDisponible ? (
        <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
          El llavero del sistema no está disponible; no se pueden guardar claves.
        </p>
      ) : null}
    </div>
  );
}
