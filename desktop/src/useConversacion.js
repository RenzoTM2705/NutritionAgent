import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "./api.js";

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
      setError("");
      setTexto("");
      setPendiente(null);
      agregar({ rol: "user", texto: limpio });
      setEnviando(true);
      try {
        const data = await call("responder", limpio, diaHoy);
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
    [agregar, avisarSiFuera, diaHoy, enviando, recibirResultado, texto],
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

  const cancelar = useCallback(() => {
    setPendiente(null);
    agregar({ rol: "sistema", texto: "Acción cancelada." });
  }, [agregar]);

  // Guarda una opción de la búsqueda en internet como alimento nuevo.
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
    limpiar,
  };
}
