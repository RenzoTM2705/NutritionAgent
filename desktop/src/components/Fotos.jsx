import { useState } from "react";
import { NUTRIENTES_EXTRA, conocido } from "../nutrientes.js";
import { Icon } from "../ui.jsx";

const LADO_MAXIMO = 1600;

/**
 * Reduce la foto y la vuelve a codificar en JPG. De paso elimina los
 * metadatos del original (lugar, fecha y modelo del teléfono).
 */
export async function prepararFoto(archivo) {
  if (!archivo?.type?.startsWith("image/")) throw new Error("Elige una foto en JPG, PNG o WebP.");
  let mapa;
  try {
    mapa = await createImageBitmap(archivo, { imageOrientation: "from-image" });
  } catch {
    throw new Error("No se pudo abrir la foto. Usa JPG, PNG o WebP.");
  }
  const escala = Math.min(1, LADO_MAXIMO / Math.max(mapa.width, mapa.height));
  const lienzo = document.createElement("canvas");
  lienzo.width = Math.max(1, Math.round(mapa.width * escala));
  lienzo.height = Math.max(1, Math.round(mapa.height * escala));
  const ctx = lienzo.getContext("2d");
  ctx.fillStyle = "#fff"; // un PNG transparente quedaría en negro
  ctx.fillRect(0, 0, lienzo.width, lienzo.height);
  ctx.drawImage(mapa, 0, 0, lienzo.width, lienzo.height);
  mapa.close?.();
  return lienzo.toDataURL("image/jpeg", 0.86);
}

/** Vista previa antes de enviar: qué se envía, a quién y para qué. */
export function FotoElegida({ foto, esLocal, onEnviar, onCancelar, ocupado }) {
  return (
    <div className="mb-2 flex flex-wrap items-start gap-4 rounded-2xl bg-white p-3 shadow-card ring-1 ring-slate-200 dark:bg-slate-900 dark:shadow-none dark:ring-slate-800">
      <img src={foto} alt="Foto elegida" className="h-24 w-24 shrink-0 rounded-xl object-cover" />
      <div className="min-w-0 flex-1 basis-56">
        <p className="text-sm font-semibold text-slate-900 dark:text-white">¿Qué hay en la foto?</p>
        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
          {esLocal
            ? "La lee el modelo de este equipo. "
            : "Se enviará a tu proveedor de IA: evita que salgan personas, recetas médicas u otros datos personales. "}
          NutritionAgent no la guarda.
        </p>
        <div className="mt-2.5 flex flex-wrap gap-2">
          <button type="button" className="btn-ghost" onClick={() => onEnviar("etiqueta")} disabled={ocupado}>
            Una etiqueta nutricional
          </button>
          <button type="button" className="btn-ghost" onClick={() => onEnviar("plato")} disabled={ocupado}>
            Un plato de comida
          </button>
          <button type="button" className="btn-quiet" onClick={onCancelar} disabled={ocupado}>
            Cancelar
          </button>
        </div>
      </div>
    </div>
  );
}

const CAMPOS = [
  { campo: "kcal", etiqueta: "Calorías", unidad: "kcal" },
  { campo: "proteina_g", etiqueta: "Proteína", unidad: "g" },
  { campo: "grasa_g", etiqueta: "Grasa", unidad: "g" },
  { campo: "carbo_g", etiqueta: "Carbohidratos", unidad: "g" },
  ...NUTRIENTES_EXTRA,
];

const aTexto = (v) => (conocido(v) ? String(Math.round(v * 100) / 100) : "");
const aNumero = (t) => {
  const limpio = t.trim().replace(",", ".");
  if (!limpio) return null;
  const n = Number(limpio);
  return Number.isFinite(n) && n >= 0 ? n : NaN;
};

/** Lo leído de la etiqueta, editable y junto a la foto para compararlo. */
export function EtiquetaLeida({ etiqueta, foto, guardada, ocupado, onGuardar }) {
  const [form, setForm] = useState(() => ({
    nombre: etiqueta.nombre || "",
    marca: etiqueta.marca || "",
    unidad_base: etiqueta.unidad_base,
    cantidad: aTexto(etiqueta.cantidad_referencia),
    ...Object.fromEntries(CAMPOS.map((c) => [c.campo, aTexto(etiqueta.valores[c.campo])])),
  }));
  const poner = (campo) => (e) => setForm((f) => ({ ...f, [campo]: e.target.value }));
  const bloqueado = guardada || ocupado;

  const cantidad = aNumero(form.cantidad);
  const valores = Object.fromEntries(CAMPOS.map((c) => [c.campo, aNumero(form[c.campo])]));
  const invalido = Object.values(valores).some(Number.isNaN);
  const listo =
    form.nombre.trim() && cantidad > 0 && !invalido && Object.values(valores).some((v) => v !== null);

  const guardar = (e) => {
    e.preventDefault();
    if (!listo || bloqueado) return;
    onGuardar({
      nombre: form.nombre.trim(),
      marca: form.marca.trim() || null,
      unidad_base: form.unidad_base,
      cantidad_referencia: cantidad,
      fuente: "Etiqueta del producto",
      ...Object.fromEntries(
        CAMPOS.filter((c) => valores[c.campo] !== null).map((c) => [`${c.campo}_por_100`, valores[c.campo]]),
      ),
    });
  };

  return (
    <form className="mt-3 rounded-2xl bg-slate-100/80 p-4 dark:bg-slate-900" onSubmit={guardar}>
      <div className="flex flex-wrap items-start gap-4">
        <img
          src={foto}
          alt="Foto de la etiqueta"
          className="max-h-[420px] min-w-0 flex-1 basis-56 rounded-xl bg-white object-contain dark:bg-slate-950"
        />
        <div className="min-w-0 flex-1 basis-60 space-y-3">
          <label className="block">
            <span className="label">Producto</span>
            <input className="input" value={form.nombre} onChange={poner("nombre")} maxLength={120} disabled={bloqueado} required />
          </label>
          <label className="block">
            <span className="label">Marca</span>
            <input className="input" value={form.marca} onChange={poner("marca")} maxLength={120} disabled={bloqueado} />
          </label>
          <div>
            <span className="label" id="etiqueta-cantidad">Los valores son por</span>
            <div className="flex gap-2">
              <input
                className="input tabular !w-24"
                inputMode="decimal"
                value={form.cantidad}
                onChange={poner("cantidad")}
                aria-labelledby="etiqueta-cantidad"
                disabled={bloqueado}
                required
              />
              <select className="input !w-auto" value={form.unidad_base} onChange={poner("unidad_base")} aria-label="Unidad" disabled={bloqueado}>
                <option value="g">gramos</option>
                <option value="ml">mililitros</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-x-3 gap-y-2">
            {CAMPOS.map((c) => (
              <label key={c.campo} className="block text-xs text-slate-600 dark:text-slate-300">
                {c.etiqueta} ({c.unidad})
                <input
                  className="input tabular mt-1 !py-1.5"
                  inputMode="decimal"
                  value={form[c.campo]}
                  onChange={poner(c.campo)}
                  placeholder="no se lee"
                  aria-invalid={Number.isNaN(valores[c.campo]) || undefined}
                  disabled={bloqueado}
                />
              </label>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="submit" className={guardada ? "btn-ghost" : "btn-primary"} disabled={bloqueado || !listo}>
          <Icon name="check" size={15} /> {guardada ? "Alimento guardado" : "Coincide con la foto: guardar"}
        </button>
        <p className="text-xs text-slate-500 dark:text-slate-400">Deja vacío lo que no aparezca: no se cuenta como cero.</p>
      </div>
    </form>
  );
}
