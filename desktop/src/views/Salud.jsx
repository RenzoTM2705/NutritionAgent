import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { call } from "../api.js";
import Markdown from "../components/Markdown.jsx";
import Reglas from "../components/Reglas.jsx";
import Tendencia from "../components/Tendencia.jsx";
import { diaCorto, fechaCorta, hoyISO } from "../utils.js";
import { Empty, ErrorBox, Field, Icon, Modal, Spinner, useConfirmar } from "../ui.jsx";

const TIPOS = [
  { id: "agua", label: "Agua", campo: "Cantidad (ml)", rapidos: [200, 250, 500] },
  { id: "presion", label: "Presión" },
  { id: "peso", label: "Peso", campo: "Peso (kg)" },
  { id: "analisis", label: "Análisis" },
  { id: "cafeina", label: "Cafeína", campo: "Cafeína (mg)", ayuda: "Una taza de café filtrado tiene unos 100 mg.", rapidos: [100] },
  { id: "alcohol", label: "Alcohol", campo: "Bebidas", ayuda: "Una bebida es una cerveza, una copa de vino o un trago corto.", rapidos: [1] },
  { id: "ejercicio", label: "Ejercicio", campo: "Minutos", rapidos: [30, 45, 60] },
  { id: "fuerza", label: "Fuerza", campo: "Minutos", rapidos: [45, 60] },
  { id: "tabaco", label: "Tabaco", campo: "Cigarrillos", ayuda: "Escribe 0 si hoy no fumaste.", rapidos: [0] },
];

const Titulo = ({ children }) => (
  <h2 className="font-display text-lg font-extrabold text-slate-950 dark:text-white">{children}</h2>
);

/** Pestaña Salud: anotar, ver cómo va y preparar la consulta. Todo se queda en el equipo. */
export default function Salud({ diaHoy, notify, onRefresh, onNavigate }) {
  const confirmar = useConfirmar();
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const [hoja, setHoja] = useState(false);

  const cargar = useCallback(async () => {
    try {
      setDatos(await call("salud", diaHoy));
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, [diaHoy]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const guardar = async (medicion) => {
    try {
      const r = await call("guardar_medicion", medicion);
      setAviso(r.aviso || "");
      notify(`Guardado: ${r.texto}`);
      await cargar();
      return true;
    } catch (e) {
      notify(e.message, "error");
      return false;
    }
  };

  const borrar = async (m) => {
    if (!(await confirmar({ titulo: "Borrar medición", mensaje: `${m.nombre}: ${m.cifra}, del ${diaCorto(m.fecha)}.`, accion: "Borrar", peligro: true })))
      return;
    try {
      await call("borrar_medicion", m.id, m.fecha);
      await cargar();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const borrarTodo = async () => {
    if (
      !(await confirmar({
        titulo: "Borrar todos los datos de salud",
        mensaje: "Se borrarán todas las mediciones, las hojas para la consulta y sus copias de seguridad. No se puede deshacer.",
        accion: "Borrar todo",
        peligro: true,
      }))
    )
      return;
    try {
      await call("borrar_salud");
      notify("Datos de salud borrados");
      await cargar();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  const ultimoPeso = datos?.peso.at(-1);
  const pesoDistinto = ultimoPeso && datos.peso_perfil && Math.abs(ultimoPeso.valor - datos.peso_perfil) >= 0.5;

  const usarPeso = async () => {
    try {
      await call("usar_peso", ultimoPeso.valor);
      notify("Peso actualizado en tu perfil");
      onRefresh?.();
      await cargar();
    } catch (e) {
      notify(e.message, "error");
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 pb-10 pt-6">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0 flex-1 basis-72">
            <h1 className="font-display text-[28px] font-extrabold leading-tight text-slate-950 dark:text-white">Salud</h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Se guarda en tu equipo, sin cifrar, y nunca se envía a la IA. No sustituye a tu médico.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-ghost" onClick={() => onNavigate("configuracion", "extensiones")}>
              <Icon name="objetivo" size={16} /> Mis metas
            </button>
            <button type="button" className="btn-primary" onClick={() => setHoja(true)}>
              <Icon name="registro" size={16} /> Hoja para la consulta
            </button>
          </div>
        </div>

        {error ? <ErrorBox onRetry={cargar}>{error}</ErrorBox> : null}
        {aviso ? (
          <div role="alert" className="mb-5 flex items-start gap-3 rounded-2xl bg-rose-50 px-4 py-3.5 text-rose-900 dark:bg-rose-500/10 dark:text-rose-100">
            <Icon name="alerta" size={18} className="mt-1 shrink-0" />
            <div className="min-w-0 flex-1">
              <Markdown texto={aviso} />
            </div>
            <button type="button" className="btn-icon" onClick={() => setAviso("")} aria-label="Cerrar aviso">
              <Icon name="x" size={15} />
            </button>
          </div>
        ) : null}

        {!datos ? (
          error ? null : <Spinner />
        ) : (
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
            <div className="space-y-5">
              <Anotar pruebas={datos.pruebas} dia={diaHoy} onGuardar={guardar} />
              <section className="card p-5">
                <Titulo>{diaHoy === hoyISO() ? "Hoy" : fechaCorta(diaHoy)}</Titulo>
                <Reglas reglas={datos.reglas} titulo="Metas y límites" className="mt-3" />
                {datos.dia.length ? (
                  <Lista lista={datos.dia} onBorrar={borrar} className="mt-4" />
                ) : (
                  <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">Todavía no has anotado nada este día.</p>
                )}
              </section>
            </div>
            <div className="space-y-5">
              {datos.semana.length ? (
                <section className="card p-5">
                  <Titulo>Últimos 7 días</Titulo>
                  <ul className="mt-3 space-y-1.5 text-sm text-slate-700 dark:text-slate-200">
                    {datos.semana.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                </section>
              ) : null}
              <section className="card p-5">
                <Titulo>Presión</Titulo>
                {datos.presion.length ? (
                  <>
                    <div className="mt-3">
                      <Tendencia
                        datos={datos.presion}
                        series={[{ campo: "valor", nombre: "Alta" }, { campo: "valor2", nombre: "Baja" }]}
                        unidad="mmHg"
                        titulo="Presión"
                      />
                    </div>
                    <Detalle lista={datos.presion} onBorrar={borrar} />
                  </>
                ) : (
                  <Vacio>Mídela sentado y en reposo, y anótala aquí.</Vacio>
                )}
              </section>
              <section className="card p-5">
                <Titulo>Peso</Titulo>
                {datos.peso.length ? (
                  <>
                    <div className="mt-3">
                      <Tendencia datos={datos.peso} series={[{ campo: "valor" }]} unidad="kg" titulo="Peso" />
                    </div>
                    {pesoDistinto ? (
                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm text-slate-600 dark:text-slate-300">
                        <span>Tu perfil dice {String(datos.peso_perfil).replace(".", ",")} kg.</span>
                        <button type="button" className="btn-ghost" onClick={usarPeso}>
                          Usar {ultimoPeso.cifra}
                        </button>
                      </div>
                    ) : null}
                    <Detalle lista={datos.peso} onBorrar={borrar} />
                  </>
                ) : (
                  <Vacio>Pésate siempre a la misma hora para poder comparar.</Vacio>
                )}
              </section>
              <section className="card p-5">
                <Titulo>Análisis</Titulo>
                {datos.analisis.length ? (
                  <Lista lista={datos.analisis} onBorrar={borrar} conFecha className="mt-3" />
                ) : (
                  <Vacio>Copia los resultados de tu informe, con su fecha. La app no los interpreta.</Vacio>
                )}
              </section>
              <div className="flex justify-end">
                <button type="button" className="btn-quiet" onClick={borrarTodo}>
                  Borrar todos los datos de salud
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
      {hoja ? <Hoja onClose={() => setHoja(false)} notify={notify} /> : null}
    </div>
  );
}

const Vacio = ({ children }) => <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">{children}</p>;

function Lista({ lista, onBorrar, conFecha = false, className = "" }) {
  return (
    <ul className={`divide-y divide-slate-200/80 dark:divide-slate-800 ${className}`}>
      {lista.map((m) => (
        <li key={m.id} className="flex items-center gap-3 py-1.5 text-sm">
          <span className="min-w-0 flex-1 text-slate-600 dark:text-slate-300">
            {m.nombre}
            <span className="text-xs text-slate-500 dark:text-slate-400">
              {conFecha ? ` · ${fechaCorta(m.fecha)}` : ""}
              {m.hora ? ` · ${m.hora}` : ""}
              {m.nota ? ` · ${m.nota}` : ""}
            </span>
          </span>
          <span className="tabular font-semibold text-slate-900 dark:text-white">{m.cifra}</span>
          <button type="button" className="btn-icon h-7 w-7" onClick={() => onBorrar(m)} aria-label={`Borrar ${m.nombre} ${m.cifra}`}>
            <Icon name="trash" size={14} />
          </button>
        </li>
      ))}
    </ul>
  );
}

function Detalle({ lista, onBorrar }) {
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-sm font-semibold text-slate-700 dark:text-slate-200">Ver mediciones</summary>
      <Lista lista={[...lista].reverse()} onBorrar={onBorrar} conFecha className="mt-2" />
    </details>
  );
}

const horaActual = () => new Date().toTimeString().slice(0, 5);

function Anotar({ pruebas, dia, onGuardar }) {
  const [tipo, setTipo] = useState("agua");
  const [v, setV] = useState({});
  const [fecha, setFecha] = useState(dia);
  const [guardando, setGuardando] = useState(false);
  const t = TIPOS.find((x) => x.id === tipo);
  const prueba = v.prueba || Object.keys(pruebas)[0];
  const unidades = pruebas[prueba].unidades;

  useEffect(() => setFecha(dia), [dia]);

  const elegir = (id) => {
    setTipo(id);
    setV({});
    setFecha(dia);
  };
  const poner = (campo) => (e) => setV({ ...v, [campo]: e.target.value });

  const enviar = async (e, valor = v.valor) => {
    e?.preventDefault();
    if (valor === undefined || valor === "") return;
    setGuardando(true);
    const ok = await onGuardar({
      tipo,
      fecha,
      valor: Number(valor),
      ...(tipo === "presion" ? { valor2: v.valor2 ? Number(v.valor2) : null } : {}),
      ...(tipo === "analisis" ? { prueba, unidad: v.unidad || unidades[0] } : {}),
      // La hora solo es cierta si se anota en el momento.
      hora: tipo !== "analisis" && fecha === hoyISO() ? horaActual() : null,
      nota: v.nota || null,
    });
    setGuardando(false);
    if (ok) setV(tipo === "analisis" ? { prueba, unidad: v.unidad } : {});
  };

  const numero = (campo, extra) => (
    <input type="number" step="any" min="0" required className="input tabular" value={v[campo] ?? ""} onChange={poner(campo)} {...extra} />
  );

  return (
    <section className="card p-5">
      <Titulo>Anotar</Titulo>
      <div className="mt-3 flex flex-wrap gap-1.5" role="group" aria-label="Qué anotar">
        {TIPOS.map((x) => (
          <button
            key={x.id}
            type="button"
            aria-pressed={tipo === x.id}
            onClick={() => elegir(x.id)}
            className="rounded-full bg-slate-100 px-3 py-1.5 text-[13px] font-semibold text-slate-600 transition hover:bg-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60 aria-pressed:bg-brand-300 aria-pressed:text-slate-950 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700 dark:aria-pressed:bg-brand-300 dark:aria-pressed:text-slate-950"
          >
            {x.label}
          </button>
        ))}
      </div>
      <form className="mt-4 space-y-3" onSubmit={enviar}>
        {tipo === "presion" ? (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Alta (sistólica)">{numero("valor", { placeholder: "120" })}</Field>
            <Field label="Baja (diastólica)">{numero("valor2", { placeholder: "80" })}</Field>
          </div>
        ) : tipo === "analisis" ? (
          <>
            <Field label="Prueba">
              <select className="input" value={prueba} onChange={(e) => setV({ ...v, prueba: e.target.value, unidad: undefined })}>
                {Object.entries(pruebas).map(([id, p]) => (
                  <option key={id} value={id}>
                    {p.nombre}
                  </option>
                ))}
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Resultado">{numero("valor")}</Field>
              <Field label="Unidad del informe">
                <select className="input" value={v.unidad || unidades[0]} onChange={poner("unidad")}>
                  {unidades.map((u) => (
                    <option key={u}>{u}</option>
                  ))}
                </select>
              </Field>
            </div>
          </>
        ) : (
          <Field label={t.campo} hint={t.ayuda}>
            {numero("valor")}
          </Field>
        )}
        {t.rapidos ? (
          <div className="flex flex-wrap gap-2">
            {t.rapidos.map((n) => (
              <button key={n} type="button" className="btn-ghost tabular" disabled={guardando} onClick={() => enviar(null, n)}>
                {n ? <Icon name="plus" size={14} /> : null}
                {n || "Hoy no fumé"} {n ? { agua: "ml", cafeina: "mg", alcohol: "bebida" }[tipo] || "min" : ""}
              </button>
            ))}
          </div>
        ) : null}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Día">
            <input type="date" className="input" value={fecha} max={hoyISO()} required onChange={(e) => setFecha(e.target.value)} />
          </Field>
          <Field label="Nota (opcional)">
            <input className="input" maxLength={300} value={v.nota ?? ""} onChange={poner("nota")} />
          </Field>
        </div>
        <div className="flex justify-end">
          <button type="submit" className="btn-primary" disabled={guardando}>
            {guardando ? <Spinner /> : <Icon name="check" size={16} />} Guardar
          </button>
        </div>
      </form>
    </section>
  );
}

function Hoja({ onClose, notify }) {
  const [dias, setDias] = useState(30);
  const [preguntas, setPreguntas] = useState("");
  const [texto, setTexto] = useState("");
  const [ruta, setRuta] = useState("");

  useEffect(() => {
    let vigente = true;
    setRuta("");
    const espera = setTimeout(() => {
      call("hoja_consulta", dias, preguntas)
        .then((t) => vigente && setTexto(t))
        .catch((e) => vigente && notify(e.message, "error"));
    }, 250);
    return () => {
      vigente = false;
      clearTimeout(espera);
    };
  }, [dias, preguntas, notify]);

  const guardar = async () => {
    try {
      setRuta(await call("guardar_hoja", dias, preguntas));
      notify("Hoja guardada en tu bóveda");
    } catch (e) {
      notify(e.message, "error");
    }
  };

  return (
    <>
      <Modal
        open
        wide
        title="Hoja para la consulta"
        onClose={onClose}
        footer={
          <>
            <button type="button" className="btn-ghost" onClick={guardar}>
              <Icon name="folder" size={16} /> Guardar en la bóveda
            </button>
            <button type="button" className="btn-primary" onClick={() => window.print()} disabled={!texto}>
              <Icon name="registro" size={16} /> Imprimir
            </button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="segmented" role="group" aria-label="Periodo">
            {[30, 90, 180].map((n) => (
              <button key={n} type="button" aria-pressed={dias === n} onClick={() => setDias(n)}>
                {n} días
              </button>
            ))}
          </div>
          <Field label="Qué quieres preguntar" hint="Una pregunta por línea.">
            <textarea className="input min-h-[72px]" value={preguntas} onChange={(e) => setPreguntas(e.target.value)} />
          </Field>
          {ruta ? <p className="break-all text-xs text-slate-500 dark:text-slate-400">Guardada en {ruta}</p> : null}
          <div className="surface p-5">{texto ? <Markdown texto={texto} /> : <Empty icon="registro" title="Preparando la hoja…" />}</div>
        </div>
      </Modal>
      {createPortal(
        <div id="impresion">
          <Markdown texto={texto} />
        </div>,
        document.body,
      )}
    </>
  );
}
