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
    .filter((m) => ROLES[m.rol] && (m.paraModelo ?? m.texto))
    .slice(-TURNOS_MEMORIA)
    .map((m) => ({ rol: ROLES[m.rol], texto: m.paraModelo ?? m.texto }));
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
    (resultado, pregunta = null) => {
      agregar({
        rol: "bot",
        // La tarjeta ya muestra las cifras; el resumen completo queda para la IA.
        texto: resultado.datos?.estimacion
          ? "Esta es mi estimación. Ajusta lo que no coincida: nada se guarda hasta que lo confirmes."
          : resultado.mensaje || "(sin mensaje)",
        paraModelo:
          resultado.para_modelo ?? (resultado.datos?.estimacion ? resultado.mensaje : undefined),
        // Filtro de salud: urgencia, permiso para enviar o una medición.
        salud: resultado.datos?.salud ? { ...resultado.datos.salud, original: pregunta } : null,
        cambio: resultado.cambio,
        error: resultado.error === "busqueda",
        candidatos: resultado.datos?.candidatos?.length
          ? resultado.datos.candidatos
          : null,
        // Avisos por fuente y si se puede ampliar a la web.
        busqueda:
          resultado.operacion?.tipo === "buscar_alimento" ? resultado.datos : null,
        // Investigación y recetas de la web: enlaces citados y avisos de
        // verificación; acciones: botones con una operación ya validada.
        fuentes: resultado.datos?.fuentes?.length ? resultado.datos.fuentes : null,
        avisos:
          resultado.operacion?.tipo !== "buscar_alimento" && resultado.datos?.avisos?.length
            ? resultado.datos.avisos
            : null,
        // Al guardar una estimación «receta» ya está guardada: no se propone.
        receta: resultado.cambio ? null : resultado.datos?.receta || null,
        // Tarjeta editable: el día y la comida que dijo el usuario van con ella.
        estimacion: resultado.datos?.estimacion || null,
        estimacionPara: resultado.datos?.estimacion
          ? { fecha: resultado.datos.fecha || null, etiqueta: resultado.datos.etiqueta || null }
          : null,
        acciones: resultado.acciones?.length ? resultado.acciones : null,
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
    // ``permiso``: el usuario acepta enviar un mensaje con datos de salud.
    async (mensaje, permiso = false) => {
      const limpio = (mensaje ?? texto).trim();
      if (!limpio || enviando) return;
      const actual = sesion.current;
      // Memoria: lo hablado antes de este mensaje (sin incluirlo).
      const historial = historialPara(mensajesRef.current);
      setError("");
      setTexto("");
      setPendiente(null);
      const id = Date.now() + Math.random();
      if (!permiso) agregar({ id, rol: "user", texto: limpio });
      setEnviando(true);
      try {
        const data = await call("responder", limpio, diaHoy, historial, modo, permiso);
        if (actual !== sesion.current) return;
        if (data.resultado.datos?.salud) {
          // Ese mensaje tampoco acompaña a los siguientes.
          setMensajes((ms) => ms.map((m) => (m.id === id ? { ...m, paraModelo: "" } : m)));
        }
        recibirResultado(data.resultado, limpio);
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

  // Botón sugerido: lanza su operación sin volver a pasar por la IA. Lo que
  // escribe en el registro vuelve como confirmación pendiente.
  const ejecutarAccion = useCallback(
    async (accion) => {
      if (enviando || !accion.operacion) return;
      const actual = sesion.current;
      setError("");
      setPendiente(null);
      agregar({ rol: "user", texto: accion.etiqueta });
      setEnviando(true);
      try {
        const data = await call("ejecutar_accion", accion.operacion, diaHoy, accion.clave);
        if (actual !== sesion.current) return;
        recibirResultado(data.resultado);
      } catch (e) {
        if (actual !== sesion.current) return;
        agregar({ rol: "bot", texto: e.message, error: true });
        avisarSiFuera("El asistente no pudo responder.", "error");
      } finally {
        if (actual === sesion.current) setEnviando(false);
      }
    },
    [agregar, avisarSiFuera, diaHoy, enviando, recibirResultado],
  );

  // «Ocultar»: quita las sugerencias del mensaje; tres veces y no vuelven.
  const descartarAcciones = useCallback((mensaje) => {
    const claves = mensaje.acciones.map((a) => a.clave).filter(Boolean);
    setMensajes((ms) =>
      ms.map((m) => (m.id === mensaje.id ? { ...m, acciones: m.acciones.filter((a) => !a.clave) } : m)),
    );
    call("descartar_sugerencias", claves).catch(() => {});
  }, []);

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
        const guardada = await call("guardar_receta", {
          nombre: receta.nombre,
          ingredientes,
          rendimiento_porciones: receta.porciones || 1,
          origen: "importada",
          url: receta.url || null,
          pasos: (receta.pasos || []).slice(0, 40).map((p) => p.slice(0, 1000)),
          sin_contar: faltan.map((g) => (g.nombre || g.texto || "").slice(0, 120)).filter(Boolean),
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

  const cambiarMensaje = useCallback((id, cambios) => {
    setMensajes((ms) => ms.map((m) => (m.id === id ? { ...m, ...cambios } : m)));
  }, []);

  // Botones del filtro de salud. Guardar una medición no pasa por la IA.
  const responderSalud = useCallback(
    async (mensaje, que) => {
      const { original, medicion } = mensaje.salud;
      if (que === "editar") {
        setTexto(original);
        return;
      }
      if (que === "enviar") {
        cambiarMensaje(mensaje.id, { saludHecho: "Enviado" });
        await enviar(original, true);
        return;
      }
      try {
        const r = await call("guardar_medicion", medicion);
        cambiarMensaje(mensaje.id, { saludHecho: "Guardado en Salud" });
        if (r.aviso) agregar({ rol: "bot", texto: r.aviso, paraModelo: "", salud: { tipo: "emergencia" } });
        onRefresh?.();
        notify(`Guardado: ${r.texto}`);
      } catch (e) {
        notify(e.message, "error");
      }
    },
    [agregar, cambiarMensaje, enviar, notify, onRefresh],
  );

  // Editar la tarjeta de estimación. Recalcula Python, sin IA; si dos cambios
  // se cruzan, el botón queda bloqueado mientras «calculando» está activo.
  const actualizarEstimacion = useCallback(
    async (mensaje, metodo, ...args) => {
      cambiarMensaje(mensaje.id, { calculando: true });
      try {
        const estimacion = await call(metodo, mensaje.estimacion.plato, ...args);
        cambiarMensaje(mensaje.id, { estimacion, calculando: false });
        return true;
      } catch (e) {
        cambiarMensaje(mensaje.id, { calculando: false });
        notify(e.message, "error");
        return false;
      }
    },
    [cambiarMensaje, notify],
  );

  const cambiarEstimacion = useCallback(
    (mensaje, ingredientes) => actualizarEstimacion(mensaje, "recalcular_estimacion", ingredientes),
    [actualizarEstimacion],
  );

  const agregarAEstimacion = useCallback(
    (mensaje, nombre) =>
      actualizarEstimacion(mensaje, "agregar_a_estimacion", mensaje.estimacion.ingredientes, nombre),
    [actualizarEstimacion],
  );

  const guardarEstimacion = useCallback(
    async (mensaje, registrar) => {
      if (enviando) return;
      const { estimacion, estimacionPara } = mensaje;
      const fecha = estimacionPara?.fecha || diaHoy;
      setEnviando(true);
      try {
        const data = await call(
          "guardar_estimacion",
          estimacion.plato,
          estimacion.ingredientes,
          registrar,
          fecha,
          estimacionPara?.etiqueta || null,
        );
        const { receta, alimentos_nuevos: nuevos = [] } = data.resultado.datos;
        cambiarMensaje(mensaje.id, { estimacionGuardada: registrar ? "registrada" : "receta" });
        agregar({
          rol: "sistema",
          texto: `${data.resultado.mensaje}${
            nuevos.length ? ` Alimentos añadidos: ${nuevos.join(", ")}.` : ""
          }`,
          paraModelo: `El usuario guardó la receta estimada «${receta.nombre}» (id: ${receta.id})${
            registrar ? ` y registró 1 porción en el día ${fecha}` : ""
          }.`,
        });
        onRefresh?.();
        notify(data.resultado.mensaje);
      } catch (e) {
        notify(e.message, "error");
      } finally {
        setEnviando(false);
      }
    },
    [agregar, cambiarMensaje, diaHoy, enviando, notify, onRefresh],
  );

  // Foto de una etiqueta o de un plato. Vive solo en memoria, en su mensaje.
  const enviarFoto = useCallback(
    async (foto, tipo) => {
      if (enviando) return;
      const actual = sesion.current;
      const esEtiqueta = tipo === "etiqueta";
      agregar({ rol: "user", texto: esEtiqueta ? "Foto de una etiqueta" : "Foto de un plato", foto });
      setEnviando(true);
      try {
        const data = await call(esEtiqueta ? "leer_etiqueta" : "estimar_foto", foto);
        if (actual !== sesion.current) return;
        if (esEtiqueta) {
          agregar({
            rol: "bot",
            texto: "Esto es lo que leí. Compáralo con la foto y corrige lo que no coincida antes de guardarlo.",
            etiqueta: data,
            foto,
            avisos: data.avisos?.length ? data.avisos : null,
          });
          avisarSiFuera("El asistente leyó la etiqueta.");
        } else {
          recibirResultado(data.resultado);
        }
      } catch (e) {
        if (actual !== sesion.current) return;
        agregar({ rol: "bot", texto: e.message, error: true });
        avisarSiFuera("El asistente no pudo leer la foto.", "error");
      } finally {
        if (actual === sesion.current) setEnviando(false);
      }
    },
    [agregar, avisarSiFuera, enviando, recibirResultado],
  );

  const guardarEtiqueta = useCallback(
    async (datos, clave) => {
      setGuardandoClave(clave);
      try {
        const alimento = await call("guardar_alimento", datos);
        setGuardados((g) => [...g, clave]);
        agregar({
          rol: "sistema",
          texto: `«${alimento.nombre}» guardado en tus alimentos.`,
          paraModelo: `El usuario guardó el alimento «${alimento.nombre}» (id: ${alimento.id}).`,
        });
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
    responderSalud,
    ejecutarAccion,
    descartarAcciones,
    confirmar,
    cancelar,
    guardarCandidato,
    guardarReceta,
    registrarCantidad,
    cambiarEstimacion,
    agregarAEstimacion,
    guardarEstimacion,
    enviarFoto,
    guardarEtiqueta,
    buscarEnWeb,
    limpiar,
  };
}
