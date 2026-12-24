import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "../api.js";
import { cx } from "../utils.js";
import { Empty, ErrorBox, Field, Icon, Modal, Pill, Spinner, useConfirmar } from "../ui.jsx";

const TIPOS = { maximo: "Máximo", minimo: "Mínimo", rango: "Rango", evitar: "Evitar", avisar: "Aviso", informar: "Solo informa", tema: "Aviso en el chat" };
const MAX_BYTES = 1024 * 1024;

const leerArchivo = (archivo) =>
  new Promise((resolver, rechazar) => {
    const lector = new FileReader();
    lector.onload = () => resolver(lector.result);
    lector.onerror = () => rechazar(new Error("No se pudo abrir el archivo."));
    lector.readAsDataURL(archivo);
  });

function Enlace({ fuente }) {
  return (
    <a
      href={fuente.url}
      target="_blank"
      rel="noreferrer"
      className="font-medium underline underline-offset-2 hover:text-brand-700 dark:hover:text-brand-300"
    >
      {fuente.titulo} ({fuente.anio})
    </a>
  );
}

function Interruptor({ activo, onClick, etiqueta, disabled }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={activo}
      aria-label={etiqueta}
      onClick={onClick}
      disabled={disabled}
      className={cx(
        "relative h-6 w-11 shrink-0 rounded-full transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/50 disabled:opacity-50",
        activo ? "bg-brand-500 dark:bg-brand-300" : "bg-slate-300 dark:bg-slate-700",
      )}
    >
      <span
        className={cx(
          "absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all dark:bg-slate-950",
          activo ? "left-[22px]" : "left-0.5",
        )}
      />
    </button>
  );
}

function Alcance({ x }) {
  return (
    <div className="space-y-2 rounded-xl bg-amber-50 px-3.5 py-3 text-sm text-amber-900 dark:bg-amber-400/[0.07] dark:text-amber-100">
      <p>{x.alcance}</p>
      <p>
        {x.revisado_por
          ? `Según su autor, la revisó ${x.revisado_por}${x.revisado_en ? ` el ${x.revisado_en}` : ""}.`
          : "Ningún profesional de la salud la ha revisado."}{" "}
        No sustituye las indicaciones de tu médico.
      </p>
    </div>
  );
}

function ListaReglas({ x }) {
  return (
    <ul className="space-y-3 text-sm">
      {x.reglas.map((r) => (
        <li key={r.id}>
          <p className="text-slate-700 dark:text-slate-200">
            <span className="font-semibold text-slate-900 dark:text-white">{TIPOS[r.tipo]}.</span> {r.texto}
          </p>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            <Enlace fuente={r.fuente} />
          </p>
        </li>
      ))}
    </ul>
  );
}

/** Configuración → Extensiones: instalar, activar, configurar, actualizar y quitar. */
export default function AjustesExtensiones({ notify, onSettingsSaved }) {
  const confirmar = useConfirmar();
  const selector = useRef(null);
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  // Extensión de salud cuyo aviso hay que aceptar antes de activarla.
  const [porAceptar, setPorAceptar] = useState(null);

  const cargar = useCallback(async () => {
    try {
      setDatos(await call("extensiones"));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const ejecutar = async (fn) => {
    setOcupado(true);
    try {
      return await fn();
    } catch (e) {
      notify(e.message, "error");
      return null;
    } finally {
      setOcupado(false);
    }
  };

  const elegir = async (ev) => {
    const archivo = ev.target.files?.[0];
    ev.target.value = "";
    if (!archivo) return;
    await ejecutar(async () => {
      if (archivo.size > MAX_BYTES) throw new Error("El paquete es demasiado grande (máximo 1 MB).");
      const contenido = await leerArchivo(archivo);
      setRevision({ contenido, ficha: await call("revisar_extension", contenido) });
    });
  };

  const instalar = () =>
    ejecutar(async () => {
      const { contenido, ficha } = revision;
      await call("instalar_extension", contenido, ficha.sha256);
      setRevision(null);
      notify(ficha.version_instalada ? `«${ficha.nombre}» actualizada` : `«${ficha.nombre}» instalada. Actívala cuando quieras.`);
      await cargar();
    });

  const quitar = async (id, nombre) => {
    if (
      !(await confirmar({
        titulo: "Quitar extensión",
        mensaje: `«${nombre}» dejará de vigilar tus límites. Tus respuestas se conservan por si la vuelves a instalar.`,
        accion: "Quitar",
        peligro: true,
      }))
    )
      return;
    await ejecutar(async () => {
      setDatos(await call("quitar_extension", id, false));
      notify(`«${nombre}» quitada`);
    });
  };

  const borrarRespuestas = async (x) => {
    if (
      !(await confirmar({
        titulo: "Quitar y borrar respuestas",
        mensaje: `Se quitará «${x.nombre}» y se borrarán tus respuestas. No se puede deshacer.`,
        accion: "Quitar y borrar",
        peligro: true,
      }))
    )
      return;
    await ejecutar(async () => {
      setDatos(await call("quitar_extension", x.id, true));
      notify(`«${x.nombre}» y tus respuestas, borradas`);
    });
  };

  const activar = (x, acepto = false) =>
    ejecutar(async () => {
      await call("activar_extension", x.id, !x.activa, acepto);
      setPorAceptar(null);
      await cargar();
      // La pestaña Salud aparece o desaparece.
      await onSettingsSaved?.();
      notify(x.activa ? `«${x.nombre}» desactivada` : `«${x.nombre}» activada`);
    });

  const ficha = revision?.ficha;

  return (
    <div className="space-y-4">
      <div className="card flex flex-wrap items-center justify-between gap-4 p-5">
        <p className="min-w-0 flex-1 basis-64 text-sm text-slate-600 dark:text-slate-300">
          Una extensión añade límites, avisos y guía para un caso concreto. Solo contiene datos, nunca programas, y todo
          se calcula en tu equipo: ni sus límites ni tus respuestas se envían a la IA.
        </p>
        <button type="button" className="btn-primary" onClick={() => selector.current?.click()} disabled={ocupado}>
          {ocupado ? <Spinner /> : <Icon name="plus" size={16} />} Instalar desde archivo
        </button>
        <input ref={selector} type="file" accept=".nutriext" className="hidden" onChange={elegir} aria-label="Archivo de extensión" />
      </div>

      {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}

      {datos?.danadas.map((d) => (
        <div key={d.id} className="card flex flex-wrap items-center justify-between gap-3 p-5" role="alert">
          <p className="min-w-0 flex-1 text-sm text-rose-700 dark:text-rose-300">
            «{d.id}» no se puede usar y sus límites no se están vigilando. {d.error} Vuelve a instalarla o quítala.
          </p>
          <button type="button" className="btn-ghost" onClick={() => quitar(d.id, d.id)} disabled={ocupado}>
            Quitar
          </button>
        </div>
      ))}

      {datos && !datos.extensiones.length && !datos.danadas.length ? (
        <div className="card">
          <Empty icon="pieza" title="No tienes extensiones">
            Instala un archivo <code>.nutriext</code> que te haya dado alguien de confianza.
          </Empty>
        </div>
      ) : null}

      {datos?.extensiones.map((x) => (
        <Extension
          key={x.id}
          x={x}
          ocupado={ocupado}
          onActivar={() => (x.salud && !x.activa && !x.aceptada ? setPorAceptar(x) : activar(x))}
          onResponder={(respuestas) =>
            ejecutar(async () => {
              await call("responder_extension", x.id, respuestas);
              await cargar();
              notify("Respuestas guardadas");
            })
          }
          onQuitar={() => quitar(x.id, x.nombre)}
          onBorrar={() => borrarRespuestas(x)}
        />
      ))}

      <Aceptar x={porAceptar} ocupado={ocupado} onClose={() => setPorAceptar(null)} onAceptar={() => activar(porAceptar, true)} />

      <Modal
        open={Boolean(ficha)}
        onClose={() => setRevision(null)}
        title={ficha?.version_instalada ? "Actualizar extensión" : "Instalar extensión"}
        wide
        footer={
          <>
            <button type="button" className="btn-ghost" onClick={() => setRevision(null)}>
              Cancelar
            </button>
            <button type="button" className="btn-primary" onClick={instalar} disabled={ocupado}>
              {ocupado ? <Spinner /> : <Icon name="check" size={16} />}
              {ficha?.version_instalada ? "Actualizar" : "Instalar"}
            </button>
          </>
        }
      >
        {ficha ? (
          <div className="space-y-4">
            <div>
              <p className="font-display text-xl font-extrabold text-slate-950 dark:text-white">{ficha.nombre}</p>
              <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">
                Versión {ficha.version} · {ficha.autor}
                {ficha.version_instalada ? ` · tienes la ${ficha.version_instalada}` : ""}
              </p>
              <p className="mt-2 text-sm text-slate-700 dark:text-slate-200">{ficha.descripcion}</p>
            </div>
            {!ficha.oficial ? (
              <p className="flex items-start gap-2 rounded-xl bg-amber-50 px-3.5 py-3 text-sm text-amber-900 dark:bg-amber-400/[0.07] dark:text-amber-100">
                <Icon name="alerta" size={16} className="mt-0.5 shrink-0" />
                <span>
                  No es un paquete publicado por NutritionAgent, y el nombre del autor no se puede comprobar. Instálalo
                  solo si confías en quien te lo dio.
                </span>
              </p>
            ) : null}
            <Alcance x={ficha} />
            <div>
              <h3 className="mb-2 text-[13px] font-semibold text-slate-600 dark:text-slate-300">Qué aplicará</h3>
              <ListaReglas x={ficha} />
            </div>
            <p className="break-all font-mono text-[11px] text-slate-500 dark:text-slate-400">SHA-256 {ficha.sha256}</p>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

function Aceptar({ x, ocupado, onClose, onAceptar }) {
  const [leido, setLeido] = useState(false);
  useEffect(() => setLeido(false), [x]);
  return (
    <Modal
      open={Boolean(x)}
      onClose={onClose}
      title={`Antes de activar «${x?.nombre ?? ""}»`}
      footer={
        <>
          <button type="button" className="btn-ghost" onClick={onClose}>
            Cancelar
          </button>
          <button type="button" className="btn-primary" onClick={onAceptar} disabled={!leido || ocupado}>
            Activar
          </button>
        </>
      }
    >
      {x ? (
        <div className="space-y-4 text-sm text-slate-700 dark:text-slate-200">
          <Alcance x={x} />
          <ul className="list-disc space-y-1.5 pl-5">
            <li>Lo que respondas y anotes en Salud se guarda en tu bóveda como texto sin cifrar. Quien use este equipo podría leerlo.</li>
            <li>Nada de eso se envía a la IA. Si escribes datos de salud en el chat, se te pregunta antes de enviarlos.</li>
            <li>Puedes borrar tus datos de salud cuando quieras, desde la pestaña Salud.</li>
          </ul>
          <label className="flex cursor-pointer items-start gap-2.5 font-medium text-slate-900 dark:text-white">
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-600" checked={leido} onChange={(e) => setLeido(e.target.checked)} />
            Lo he leído y acepto guardar estos datos en mi equipo.
          </label>
        </div>
      ) : null}
    </Modal>
  );
}

function Extension({ x, ocupado, onActivar, onResponder, onQuitar, onBorrar }) {
  const faltan = x.preguntas.filter((q) => q.valor === null || q.valor === undefined).length;
  return (
    <article className="card space-y-4 p-5" aria-labelledby={`ext-${x.id}`}>
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 id={`ext-${x.id}`} className="font-display text-lg font-extrabold text-slate-950 dark:text-white">
            {x.nombre}
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Versión {x.version} · {x.autor}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {!x.oficial ? <Pill tone="amber">No oficial</Pill> : null}
          <Interruptor activo={x.activa} onClick={onActivar} etiqueta={`Activar ${x.nombre}`} disabled={ocupado} />
        </div>
      </div>
      <p className="text-sm text-slate-600 dark:text-slate-300">{x.descripcion}</p>
      <Alcance x={x} />

      {x.preguntas.length ? (
        <Preguntas
          key={JSON.stringify(x.preguntas.map((q) => q.valor))}
          preguntas={x.preguntas}
          faltan={faltan}
          ocupado={ocupado}
          onGuardar={onResponder}
        />
      ) : null}

      {x.sin_aplicar?.length ? (
        <div className="text-sm text-slate-600 dark:text-slate-300">
          <p className="font-semibold text-slate-800 dark:text-slate-100">Todavía sin vigilar</p>
          <ul className="mt-1 space-y-1">
            {x.sin_aplicar.map((s, i) => (
              <li key={i}>
                {s.texto} <span className="text-amber-800 dark:text-amber-200">Falta {s.falta}.</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <details>
        <summary className="cursor-pointer text-sm font-semibold text-slate-700 dark:text-slate-200">
          Reglas y fuentes
        </summary>
        <div className="mt-3">
          <ListaReglas x={x} />
        </div>
      </details>
      {x.guia.length ? (
        <details>
          <summary className="cursor-pointer text-sm font-semibold text-slate-700 dark:text-slate-200">Guía</summary>
          <div className="mt-3 space-y-4 text-sm">
            {x.guia.map((g) => (
              <div key={g.titulo}>
                <h3 className="font-semibold text-slate-900 dark:text-white">{g.titulo}</h3>
                <p className="mt-1 whitespace-pre-line text-slate-600 dark:text-slate-300">{g.texto}</p>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  <Enlace fuente={g.fuente} />
                </p>
              </div>
            ))}
          </div>
        </details>
      ) : null}

      <div className="flex flex-wrap justify-end gap-2">
        {x.preguntas.length > faltan ? (
          <button type="button" className="btn-quiet" onClick={onBorrar} disabled={ocupado}>
            Quitar y borrar respuestas
          </button>
        ) : null}
        <button type="button" className="btn-ghost" onClick={onQuitar} disabled={ocupado}>
          <Icon name="trash" size={15} /> Quitar
        </button>
      </div>
    </article>
  );
}

function Preguntas({ preguntas, faltan, ocupado, onGuardar }) {
  const inicial = () =>
    Object.fromEntries(
      preguntas.map((q) => [
        q.id,
        q.valor === null || q.valor === undefined ? "" : q.respuesta === "si_no" ? (q.valor ? "si" : "no") : String(q.valor),
      ]),
    );
  const [valores, setValores] = useState(inicial);
  const cambiado = JSON.stringify(valores) !== JSON.stringify(inicial());

  const guardar = (e) => {
    e.preventDefault();
    onGuardar(
      Object.fromEntries(
        preguntas.map((q) => {
          const v = valores[q.id];
          if (v === "") return [q.id, null];
          if (q.respuesta === "si_no") return [q.id, v === "si"];
          return [q.id, q.respuesta === "numero" ? Number(v) : v];
        }),
      ),
    );
  };

  return (
    <form className="space-y-3" onSubmit={guardar}>
      <p className="text-[13px] font-semibold text-slate-600 dark:text-slate-300">
        Tus datos
        <span className="font-normal text-slate-500 dark:text-slate-400">
          {" "}
          · se guardan en tu equipo{faltan ? ` · ${faltan} sin responder` : ""}
        </span>
      </p>
      {preguntas.map((q) => (
        <Field key={q.id} label={q.unidad ? `${q.texto} (${q.unidad})` : q.texto} hint={q.ayuda}>
          {q.respuesta === "fecha" ? (
            <input
              type="date"
              className="input"
              value={valores[q.id]}
              onChange={(e) => setValores({ ...valores, [q.id]: e.target.value })}
            />
          ) : q.respuesta === "numero" ? (
            <input
              type="number"
              step="any"
              min={q.minimo ?? 0}
              max={q.maximo ?? undefined}
              className="input"
              value={valores[q.id]}
              onChange={(e) => setValores({ ...valores, [q.id]: e.target.value })}
              placeholder="Sin responder"
            />
          ) : (
            <select
              className="input"
              value={valores[q.id]}
              onChange={(e) => setValores({ ...valores, [q.id]: e.target.value })}
            >
              <option value="">Sin responder</option>
              {q.respuesta === "si_no" ? (
                <>
                  <option value="si">Sí</option>
                  <option value="no">No</option>
                </>
              ) : (
                q.opciones.map((o) => <option key={o}>{o}</option>)
              )}
            </select>
          )}
        </Field>
      ))}
      <div className="flex justify-end">
        <button type="submit" className="btn-ghost" disabled={ocupado || !cambiado}>
          Guardar respuestas
        </button>
      </div>
    </form>
  );
}
