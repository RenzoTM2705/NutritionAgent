const bridge = () => window.pywebview?.api;

export function apiDisponible() {
  return Boolean(bridge());
}

export function esperarApi(timeoutMs = 12000) {
  if (apiDisponible()) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const t0 = Date.now();
    const timer = setInterval(() => {
      if (apiDisponible()) {
        clearInterval(timer);
        resolve();
      } else if (Date.now() - t0 > timeoutMs) {
        clearInterval(timer);
        reject(
          new Error(
            "No se pudo conectar con el backend de NutricionAgent. " +
              "Inicia la app con 'python -m app.desktop'.",
          ),
        );
      }
    }, 120);
  });
}

export async function call(method, ...args) {
  const api = bridge();
  if (!api) throw new Error("La API de escritorio no está disponible.");
  const res = await api[method](...args);
  if (!res || res.ok !== true) {
    throw new Error(res?.error || `Error al ejecutar ${method}.`);
  }
  return res.data;
}
