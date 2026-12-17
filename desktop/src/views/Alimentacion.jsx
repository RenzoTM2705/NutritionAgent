import Alimentos from "./Alimentos.jsx";
import Recetas from "./Recetas.jsx";

const SUBVISTAS = [
  { id: "alimentos", label: "Alimentos" },
  { id: "recetas", label: "Recetas" },
];

/** Pestaña Alimentación: tus alimentos con sus datos y tus recetas. */
export default function Alimentacion({ sub, setSub, preguntar, ...props }) {
  const Vista = sub === "recetas" ? Recetas : Alimentos;
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 pb-10 pt-6">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="font-display text-[28px] font-extrabold leading-tight text-slate-950 dark:text-white">
              Alimentación
            </h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Los alimentos que conoce tu agente y las recetas que armas con ellos.
            </p>
          </div>
          <div className="segmented" role="tablist" aria-label="Alimentación">
            {SUBVISTAS.map((s) => (
              <button
                key={s.id}
                type="button"
                role="tab"
                aria-selected={sub === s.id}
                onClick={() => setSub(s.id)}
              >
                {s.label}
              </button>
            ))}
          </div>
        </div>
        <div role="tabpanel" className="animate-fade-up" key={sub}>
          <Vista {...props} preguntar={preguntar} />
        </div>
      </div>
    </div>
  );
}
