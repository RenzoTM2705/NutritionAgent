export function cx(...parts) {
  return parts.filter(Boolean).join(" ");
}

export function num(value, decimals = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Number(value).toLocaleString("es-PE", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function kcal(value) {
  return value === null || value === undefined
    ? "—"
    : Math.round(Number(value)).toLocaleString("es-PE");
}

export function fechaLarga(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T12:00:00`);
  const texto = d.toLocaleDateString("es-PE", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
  // es-PE devuelve todo en minúsculas; solo capitalizamos la primera letra.
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

export function diaCorto(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T12:00:00`);
  return d.toLocaleDateString("es-PE", { day: "numeric", month: "short" });
}

export function fechaCorta(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T12:00:00`);
  return d.toLocaleDateString("es-PE", { day: "2-digit", month: "short" });
}

export function hoyISO() {
  const d = new Date();
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 10);
}

export function sumarDias(iso, dias) {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + dias);
  return d.toISOString().slice(0, 10);
}

export function slug(texto) {
  return texto
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
}

export const UNIDADES = [
  { value: "g", label: "gramos" },
  { value: "ml", label: "mililitros" },
  { value: "unidad", label: "unidades" },
  { value: "porcion", label: "porciones" },
];

// Base de los valores nutricionales: solo masa o volumen.
export const UNIDADES_BASE = UNIDADES.filter((u) =>
  ["g", "ml"].includes(u.value),
);

export function colorFuente(fuente) {
  switch (fuente) {
    case "calculado":
      return "bg-brand-100 text-brand-800 dark:bg-brand-900/40 dark:text-brand-200";
    case "estimado":
      return "bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200";
    case "parcial":
      return "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200";
    default:
      return "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300";
  }
}
