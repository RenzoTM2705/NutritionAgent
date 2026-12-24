import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "./api.js";
import { extrasDe } from "./nutrientes.js";

// Turnos que se envían al modelo como memoria. El backend vuelve a recortar;
// pocos turnos porque un modelo local pequeño se pierde con prompts largos.
const TURNOS_MEMORIA = 6;
const ROLES = { user: "usuario", bot: "asistente", sistema: "sistema" };

/** Últimos turnos en el formato que espera el backend. */
function historialPara(mensajes) {
  return mensajes
    .filter((m) => ROLES[m.rol] && (m.paraModelo || m.texto))
    .slice(-TURNOS_MEMORIA)
    .map((m) => ({ rol: ROLES[m.rol], texto: m.paraModelo || m.texto }));
}

/**
 * Estado de la conversación con el asistente.
 *
 * Vive en App, no en la vista Asistente: al cambiar de pestaña la vista se
 * desmonta, pero la conversación, el borrador y la petición en curso siguen
 * aquí. Si la respuesta llega mientras el usuario está en otra pestaña, se
 * guarda igual y se marca como no leída.
 */
export function useConversacion({ visible, diaHoy, notify, onRefresh }) {
  const [mensajes, setMensajes] = useState([]);
  const [texto, setTexto] = useState("");
  // Cómo investigar: "auto", "web" o "profundo". No afecta a los registros.
  const [modo, setModo] = useState("auto");
  const [enviando, setEnviando] = useState(false);
  const [pendiente, setPendiente] = useState(null);
  const [error, setError] = useState("");
  const [sinLeer, setSinLeer] = useState(false);
  const [guardados, setGuardados] = useState([]);
  const [guardandoClave, setGuardandoClave] = useState(null);

  // Valores actuales para los callbacks asíncronos: una respuesta que llega
  // tarde debe saber si el usuario sigue en la pestaña en ese momento.
  const visibleRef = useRef(visible);
  visibleRef.current = visible;
  // Cada limpieza invalida las respuestas que aún estén en camino.
  const sesion = useRef(0);
  // Mensajes actuales, para armar el historial sin depender de un cierre viejo.
  const mensajesRef = useRef(mensajes);
  mensajesRef.current = mensajes;

  useEffect(() => {
    if (visible) setSinLeer(false);
  }, [visible]);

  const agregar = useCallback((mensaje) => {
    setMensajes((m) => [...m, { id: Date.now() + Math.random(), ...mensaje }]);
  }, []);

  const avisarSiFuera = useCallback(
    (textoAviso, tipo = "info") => {
      if (visibleRef.current) return;
      setSinLeer(true);
      notify(textoAviso, tipo);
    },
    [notify],
  );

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
        // Avisos por fuente y si se puede ampliar a la web.
        busqueda:
          resultado.operacion?.tipo === "buscar_alimento" ? resultado.datos : null,
        // Investigación y recetas de la web: enlaces citados y avisos de
        // verificación; sugerencias: frases listas para enviar.
        fuentes: resultado.datos?.fuentes?.length ? resultado.datos.fuentes : null,
        avisos:
          resultado.operacion?.tipo !== "buscar_alimento" && resultado.datos?.avisos?.length
            ? resultado.datos.avisos
            : null,
        receta: resultado.datos?.receta || null,
        sugerencias: resultado.datos?.sugerencias?.length ? resultado.datos.sugerencias : null,
      });
      if (resultado.requiere_confirmacion && resultado.operacion) {
        setPendiente(resultado);
      }
      if (resultado.cambio) onRefresh?.();
      avisarSiFuera(
        resultado.requiere_confirmacion
          ? "El asistente necesita tu confirmación."
          : "El asistente respondió.",
      );
    },
    [agregar, avisarSiFuera, onRefresh],
  );

  const enviar = useCallback(
    async (mensaje) => {
      const limpio = (mensaje ?? texto).trim();
      if (!limpio || enviando) return;
      const actual = sesion.current;
      // Memoria: lo hablado antes de este mensaje (sin incluirlo).
      const historial = historialPara(mensajesRef.current);
      setError("");
      setTexto("");
      setPendiente(null);
      agregar({ rol: "user", texto: limpio });
      setEnviando(true);
      try {
        const data = await call("responder", limpio, diaHoy, historial, modo);
        if (actual !== sesion.current) return;
        recibirResultado(data.resultado);
      } catch (e) {
        if (actual !== sesion.current) return;
        setError(e.message);
        agregar({ rol: "bot", texto: e.message, error: true });
        avisarSiFuera("El asistente no pudo responder.", "error");
      } finally {
        if (actual === sesion.current) setEnviando(false);
      }
    },
    [agregar, avisarSiFuera, diaHoy, enviando, modo, recibirResultado, texto],
  );

  const confirmar = useCallback(async () => {
    if (!pendiente) return;
    const actual = sesion.current;
    setEnviando(true);
    setError("");
    try {
      const data = await call("confirmar", pendiente.operacion, diaHoy);
      if (actual !== sesion.current) return;
      setPendiente(null);
      recibirResultado(data.resultado);
    } catch (e) {
      if (actual !== sesion.current) return;
      setError(e.message);
      notify(e.message, "error");
    } finally {
      if (actual === sesion.current) setEnviando(false);
    }
  }, [diaHoy, notify, pendiente, recibirResultado]);

  // «Buscar también en la web» desde una respuesta del asistente. No pasa por
  // el modelo: llama directamente a la búsqueda (USDA y OFF salen de caché).
  const buscarEnWeb = useCallback(
    async (consulta, origen = null) => {
      if (enviando || !consulta) return;
      const actual = sesion.current;
      setEnviando(true);
      try {
        const respuesta = await call("buscar_alimento_internet", consulta, true);
        // Se conserva la cantidad que el usuario dijo en la búsqueda original.
        const datos = { ...respuesta, cantidad: origen?.cantidad ?? null, unidad: origen?.unidad ?? null };
        if (actual !== sesion.current) return;
        // Solo lo nuevo: USDA y Open Food Facts ya están en el mensaje anterior.
        const web = (datos.candidatos || []).filter((c) => c.confianza === "web");
        agregar({
          rol: "bot",
          texto: web.length
            ? `Encontré ${web.length} opción(es) en la web para «${consulta}». Revisa la cita de cada una antes de guardarla.`
            : `No encontré valores fiables de «${consulta}» en la web.`,
          candidatos: web.length ? web : null,
          busqueda: datos,
        });
        avisarSiFuera("El asistente respondió.");
      } catch (e) {
        if (actual !== sesion.current) return;
        agregar({ rol: "bot", texto: e.message, error: true });
      } finally {
        if (actual === sesion.current) setEnviando(false);
      }
    },
    [agregar, avisarSiFuera, enviando],
  );

  const cancelar = useCallback(() => {
    setPendiente(null);
    agregar({ rol: "sistema", texto: "Acción cancelada." });
  }, [agregar]);

  // Guarda una opción de la búsqueda en internet como alimento nuevo.
  // `busqueda` es la del mensaje de origen: si el usuario dijo cuánto comió
  // («188 g de huevos revueltos»), se ofrece registrarlo con un botón.
  const guardarCandidato = useCallback(
    async (c, clave, busqueda) => {
      setGuardandoClave(clave);
      try {
        const alimento = await call("guardar_alimento", {
          // USDA viene en inglés: se guarda con el nombre en español.
          nombre: c.nombre_es || c.nombre,
          unidad_base: c.unidad_base,
          kcal_por_100: c.kcal_por_100,
          proteina_g_por_100: c.proteina_g_por_100,
          grasa_g_por_100: c.grasa_g_por_100,
          carbo_g_por_100: c.carbo_g_por_100,
          ...extrasDe(c),
          notas: c.notas,
        });
        setGuardados((g) => [...g, clave]);
        const unidad = busqueda?.unidad || "g";
        // Solo g/ml coinciden con un alimento recién guardado (sin peso por
        // unidad); si no, el usuario puede pedirlo en el chat.
        const accion =
          busqueda?.cantidad && unidad === alimento.unidad_base
            ? {
                alimento_id: alimento.id,
                nombre: alimento.nombre,
                cantidad: busqueda.cantidad,
                unidad,
                hecho: false,
              }
            : null;
        agregar({
          rol: "sistema",
          texto: accion
            ? `«${alimento.nombre}» guardado en tus alimentos.`
            : `«${alimento.nombre}» guardado en tus alimentos. Ya puedes registrarlo, por ejemplo: “comí 100 g de ${alimento.nombre.toLowerCase()}”.`,
          // Lo que verá el modelo en la memoria: nombre e id exactos.
          paraModelo: `El usuario guardó el alimento «${alimento.nombre}» (id: ${alimento.id})${
            busqueda?.cantidad ? `; había dicho que comió ${busqueda.cantidad} ${unidad}` : ""
          }.`,
          accion,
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

  // Guarda la receta que el agente encontró en la web. Solo con los
  // ingredientes que ya están en Alimentación y tienen cantidad.
  const guardarReceta = useCallback(
    async (receta, clave) => {
      const ingredientes = (receta.ingredientes || [])
        .filter((g) => g.alimento_id && g.cantidad && g.unidad)
        .map((g) => ({ alimento_id: g.alimento_id, cantidad: g.cantidad, unidad: g.unidad }));
      if (!ingredientes.length) return;
      setGuardandoClave(clave);
      try {
        const faltan = (receta.ingredientes || []).filter((g) => !(g.alimento_id && g.cantidad));
        const notas = [
          receta.url ? `Fuente: ${receta.url}` : null,
          faltan.length ? `Sin guardar: ${faltan.map((g) => g.texto || g.nombre).join("; ")}` : null,
          receta.pasos?.length ? receta.pasos.map((p, i) => `${i + 1}. ${p}`).join("\n") : null,
        ]
          .filter(Boolean)
          .join("\n")
          .slice(0, 1000);
        const guardada = await call("guardar_receta", {
          nombre: receta.nombre,
          ingredientes,
          rendimiento_porciones: receta.porciones || 1,
          notas: notas || null,
        });
        setGuardados((g) => [...g, clave]);
        agregar({
          rol: "sistema",
          texto: `Receta «${guardada.nombre}» guardada en Alimentación.`,
          paraModelo: `El usuario guardó la receta «${guardada.nombre}» (id: ${guardada.id}).`,
        });
        onRefresh?.();
        notify(`Receta «${guardada.nombre}» guardada`);
      } catch (e) {
        notify(e.message, "error");
      } finally {
        setGuardandoClave(null);
      }
    },
    [agregar, notify, onRefresh],
  );

  // Botón «Registrar 188 g hoy»: registra la cantidad que el usuario ya dijo,
  // sin volver a preguntarle ni pasar por el modelo.
  const registrarCantidad = useCallback(
    async (mensajeId, accion) => {
      if (!accion || accion.hecho || enviando) return;
      setEnviando(true);
      try {
        const data = await call(
          "agregar_item",
          accion.alimento_id,
          accion.cantidad,
          accion.unidad,
          null,
          diaHoy,
        );
        setMensajes((ms) =>
          ms.map((m) =>
            m.id === mensajeId ? { ...m, accion: { ...m.accion, hecho: true } } : m,
          ),
        );
        agregar({
          rol: "sistema",
          texto: data?.resultado?.mensaje || `Registrado: ${accion.cantidad} ${accion.unidad} de ${accion.nombre}.`,
          paraModelo: `Se registró ${accion.cantidad} ${accion.unidad} de «${accion.nombre}» en el día ${diaHoy}.`,
        });
        onRefresh?.();
        notify(`Registrado: ${accion.cantidad} ${accion.unidad} de ${accion.nombre}`);
      } catch (e) {
        notify(e.message, "error");
      } finally {
        setEnviando(false);
      }
    },
    [agregar, diaHoy, enviando, notify, onRefresh],
  );

  // Solo se permite con la conversación en reposo, para no cortar nada.
  const limpiar = useCallback(() => {
    if (enviando) return false;
    sesion.current += 1;
    setMensajes([]);
    setPendiente(null);
    setError("");
    setGuardados([]);
    setSinLeer(false);
    return true;
  }, [enviando]);

  return {
    mensajes,
    texto,
    setTexto,
    modo,
    setModo,
    enviando,
    pendiente,
    error,
    sinLeer,
    guardados,
    guardandoClave,
    enviar,
    confirmar,
    cancelar,
    guardarCandidato,
    guardarReceta,
    registrarCantidad,
    buscarEnWeb,
    limpiar,
  };
}
