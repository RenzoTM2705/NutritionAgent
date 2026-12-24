import { useCallback, useEffect, useState } from "react";
import { call } from "../api.js";
import { cantidadDe, conocido } from "../nutrientes.js";
import { cx, kcal } from "../utils.js";
import { Empty, ErrorBox, Icon, Modal, Spinner } from "../ui.jsx";

/**
 * Propone valores para los nutrientes que le faltan a un alimento guardado.
 * El usuario elige la opción y qué datos añadir; lo que ya tenía no cambia.
 */
export default function CompletarDatos({ alimento, onClose, onGuardado, notify }) {
  const [consulta, setConsulta] = useState("");
  const [estado, setEstado] = useState({ cargando: false, error: "", datos: null });
  const [elegida, setElegida] = useState(null);
  const [excluidos, setExcluidos] = useState([]);
  const [guardando, setGuardando] = useState(false);
  const id = alimento?.id;

  const buscar = useCallback(
    async (texto) => {
      setElegida(null);
      setExcluidos([]);
      setEstado({ cargando: true, error: "", datos: null });
      try {
        const datos = await call("completar_alimento", id, texto);
        setEstado({ cargando: false, error: "", datos });
      } catch (e) {
        setEstado({ cargando: false, error: e.message, datos: null });
      }
    },
    [id],
  );

  // Al abrir no se busca solo: buscar envía el nombre a USDA y Open Food Facts.
  useEffect(() => {
    if (!alimento) return;
    setConsulta(alimento.nombre);
    setElegida(null);
    setExcluidos([]);
    setEstado({ cargando: false, error: "", datos: null });
  }, [alimento]);

  const opciones = estado.datos?.opciones || [];
  const opcion = elegida === null ? null : opciones[elegida];
  const valores = (opcion?.propuesta.valores || []).filter((v) => !excluidos.includes(v.campo));

  const guardar = async () => {
    setGuardando(true);
    try {
      await call(
        "guardar_completado",
        id,
        Object.fromEntries(valores.map((v) => [v.campo, v.valor])),
        opcion.notas,
      );
      notify(valores.length === 1 ? "1 dato añadido" : `${valores.length} datos añadidos`);
      onGuardado();
    } catch (e) {
      notify(e.message, "error");
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Modal
      open={Boolean(alimento)}
      onClose={onClose}
      title={`Completar «${alimento?.nombre || ""}»`}
      wide
      footer={
        <>
          <button type="button" className="btn-ghost" onClick={onClose}>
            Cancelar
          </button>
          <button type="button" className="btn-primary" onClick={guardar} disabled={!valores.length || guardando}>
            {guardando ? <Spinner /> : <Icon name="check" size={16} />}
            {valores.length ? `Añadir ${valores.length} ${valores.length === 1 ? "dato" : "datos"}` : "Añadir datos"}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (consulta.trim()) buscar(consulta.trim());
          }}
        >
          <label className="min-w-0 flex-1 basis-60">
            <span className="label">Nombre o código de barras</span>
            <input className="input" value={consulta} onChange={(e) => setConsulta(e.target.value)} data-autofocus />
          </label>
          <button type="submit" className="btn-ghost shrink-0" disabled={!consulta.trim() || estado.cargando}>
            {estado.cargando ? <Spinner /> : <Icon name="search" size={16} />} Buscar
          </button>
        </form>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Se envía solo este texto a USDA y Open Food Facts. Los valores que ya
          tienes no cambian.
        </p>

        {estado.error ? <ErrorBox onRetry={() => buscar(consulta.trim())}>{estado.error}</ErrorBox> : null}
        {estado.datos?.avisos.map((a) => (
          <p key={a} className="flex items-start gap-1.5 text-xs text-amber-800 dark:text-amber-200">
            <Icon name="alerta" size={13} className="mt-0.5 shrink-0" />
            {a}
          </p>
        ))}
        {estado.datos && !opciones.length ? (
          <Empty icon="search" title="Sin datos nuevos">
            Prueba con un nombre más general o copia los valores de la etiqueta
            con «Editar».
          </Empty>
        ) : null}

        {opciones.length ? (
          <fieldset>
            <legend className="mb-1 text-[13px] font-semibold text-slate-600 dark:text-slate-300">
              Elige el que coincida con tu alimento (valores por 100)
            </legend>
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {opciones.map((o, i) => {
                const activa = elegida === i;
                return (
                  <li key={`${o.codigo || o.nombre}-${i}`} className="py-3">
                    <label className="flex cursor-pointer items-start gap-3">
                      <input
                        type="radio"
                        name="opcion-completar"
                        className="mt-1 accent-brand-500"
                        checked={activa}
                        onChange={() => {
                          setElegida(i);
                          setExcluidos([]);
                        }}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-semibold text-slate-800 dark:text-slate-100">
                          {o.nombre}
                          {o.marca ? <span className="font-normal text-slate-500 dark:text-slate-400"> · {o.marca}</span> : null}
                        </span>
                        <span className="tabular block text-xs text-slate-500 dark:text-slate-400">
                          {o.fuente}
                          {conocido(o.kcal_por_100) ? ` · ${kcal(o.kcal_por_100)} kcal` : ""}
                          {activa ? "" : ` · ${o.propuesta.valores.length} ${o.propuesta.valores.length === 1 ? "dato nuevo" : "datos nuevos"}`}
                        </span>
                      </span>
                    </label>
                    {o.propuesta.avisos.map((a) => (
                      <p key={a} className="ml-7 mt-1 flex items-start gap-1 text-xs text-amber-800 dark:text-amber-200">
                        <Icon name="alerta" size={13} className="mt-0.5 shrink-0" />
                        {a}
                      </p>
                    ))}
                    {activa ? (
                      <ul className="ml-7 mt-2 grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
                        {o.propuesta.valores.map((v) => {
                          const incluido = !excluidos.includes(v.campo);
                          return (
                            <li key={v.campo}>
                              <label className="flex cursor-pointer items-center gap-2 text-sm">
                                <input
                                  type="checkbox"
                                  className="accent-brand-500"
                                  checked={incluido}
                                  onChange={() =>
                                    setExcluidos((x) =>
                                      incluido ? [...x, v.campo] : x.filter((c) => c !== v.campo),
                                    )
                                  }
                                />
                                <span className="text-slate-600 dark:text-slate-300">{v.etiqueta}</span>
                                <span
                                  className={cx(
                                    "tabular ml-auto font-semibold",
                                    incluido ? "text-slate-800 dark:text-slate-100" : "text-slate-400 line-through",
                                  )}
                                >
                                  {cantidadDe(v.valor, v.unidad)}
                                </span>
                              </label>
                            </li>
                          );
                        })}
                      </ul>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </fieldset>
        ) : null}
      </div>
    </Modal>
  );
}
