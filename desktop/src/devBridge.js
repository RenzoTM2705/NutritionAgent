// Solo en `pnpm dev:bridge`: simula window.pywebview.api con el puente HTTP
// de tools/dev/bridge.py para revisar la interfaz en un navegador normal.
// En la app real (y en `pnpm dev` con la ventana nativa) no se usa.
export function instalarPuenteDev() {
  if (!import.meta.env.DEV || import.meta.env.VITE_DEV_BRIDGE !== "1") return;
  if (window.pywebview?.api) return;
  const api = new Proxy(
    {},
    {
      get: (_, metodo) => async (...args) => {
        const res = await fetch(`/api/${String(metodo)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(args),
        });
        return res.json();
      },
    },
  );
  window.pywebview = { api };
}
