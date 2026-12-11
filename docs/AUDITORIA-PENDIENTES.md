# Correcciones pendientes de la auditoría de `develop`

Fecha de la auditoría: 2026-12-11.
Commit auditado: `ce2c2e1` (`develop`).

> **Estado: resuelto.** Las diez tareas (incluida la opcional) se aplicaron en la rama
> `fix/auditoria-develop` y se fusionaron en `develop` con el commit `af50dcd`
> («Fusiona las correcciones de la auditoría de develop»). Resultado: 417 pruebas
> pasan y el lint solo deja `B905` en `app/core/reports.py`, fuera de alcance.
> Este documento queda como registro; no vuelvas a aplicar las tareas.

Este documento es una lista de tareas para quien las implemente (persona o modelo).
Cada tarea indica el archivo, el código actual, el cambio exacto y cómo comprobar
que quedó bien. Haz **solo** lo que se pide aquí. Si algo no coincide con lo
descrito (líneas movidas, código distinto), busca el fragmento por su contenido.
No improvises otra solución; detente y repórtalo.

---

## 0. Reglas obligatorias

1. **No toques `main`.** No hagas commits, merges ni pushes a `main`.
2. **No toques `data/` ni `.env`.** No los leas para modificarlos, no los borres, no los subas.
3. Trabaja en una rama nueva creada desde `develop`:
   ```powershell
   cd E:\Proyectos\NutricionAgent
   git switch develop
   git pull origin develop
   git switch -c fix/auditoria-develop
   ```
4. No hagas commits directos en `develop`. La fusión se hace al final con `--no-ff` (sección 4).
5. No cambies dependencias (`package.json`, `requirements*.txt`) ni actualices versiones mayores
   (React 19, Vite 8, Tailwind 4, pywebview 6 quedan **fuera de alcance**).
6. No rediseñes la interfaz: no cambies colores, tamaños, textos visibles ni la distribución,
   salvo lo que diga explícitamente cada tarea.
7. Textos para el usuario en español, con tildes correctas, guardados en UTF-8.
   PowerShell muestra las tildes mal (`estǭ`, `A�n`); eso es la consola, no el archivo. No "corrijas" esos caracteres.
8. Haz un commit por tarea (o por grupo indicado), con el mensaje que se sugiere.

### Comandos de verificación (se usan en todas las tareas)

```powershell
# Pruebas de Python (deben seguir pasando las 417 o más)
cd E:\Proyectos\NutricionAgent
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider

# Build del frontend (debe terminar sin errores)
cd E:\Proyectos\NutricionAgent\desktop
npm run build

# Lint de Python (ruff ya está instalado en el .venv)
cd E:\Proyectos\NutricionAgent
.\.venv\Scripts\python.exe -m ruff check app run.py --select E,F,W,B --ignore E501,W291,W292,W293
```

Para probar la interfaz real: `.\.venv\Scripts\python.exe -m app.desktop` desde la raíz del repo,
después de `npm run build`.

---

## 1. Errores de prioridad alta

### Tarea 1. El modal no enfoca un campo al editar y el foco se escapa con Tab

**Archivo:** `desktop/src/ui.jsx`, componente `Modal` (aprox. líneas 177-223).

**Problema:** el foco inicial usa `querySelector("input, select, textarea")`, que también encuentra
inputs deshabilitados. En "Editar alimento" (`views/Alimentos.jsx`, input ID con `disabled={editando}`)
y "Editar receta" (`views/Recetas.jsx`, igual) el primer input está deshabilitado. `focus()` no
hace nada y el foco se queda en la tabla del fondo. Además, el atrapado de Tab solo actúa cuando el
foco ya está en el primer o el último control del modal, así que no recupera un foco que esté fuera.

**Cambio 1.1.** Sustituye esta línea:

```js
      const campo = panel.current?.querySelector("input, select, textarea");
```

por:

```js
      const campo = panel.current?.querySelector(
        'input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled])',
      );
```

**Cambio 1.2.** En la función `onKey`, sustituye el bloque:

```js
      const primero = controles[0];
      const ultimo = controles[controles.length - 1];
      if (e.shiftKey && document.activeElement === primero) {
```

por:

```js
      const primero = controles[0];
      const ultimo = controles[controles.length - 1];
      if (!panel.current.contains(document.activeElement)) {
        e.preventDefault();
        (e.shiftKey ? ultimo : primero).focus();
        return;
      }
      if (e.shiftKey && document.activeElement === primero) {
```

**Criterios de aceptación:**
- En Alimentos, pulsa "Editar" en una fila: el foco queda en el primer campo editable (Nombre), no en el ID.
- Con el modal abierto, pulsar Tab repetidamente recorre solo los controles del modal. Nunca llega a la tabla ni al menú lateral.
- Shift+Tab desde el primer control va al último del modal.
- "Nuevo alimento" y "Nueva receta" siguen enfocando el campo ID (habilitado).
- Al cerrar el modal, el foco vuelve al botón que lo abrió (esto ya funciona y no debe romperse).

**Commit:** `fix(ui): foco del modal en el primer campo habilitado y atrapado completo`

---

## 2. Errores de prioridad media

### Tarea 2. El cálculo de kcal de Recetas no coincide con el backend

**Archivo:** `desktop/src/views/Recetas.jsx`, función `resumenReceta` (aprox. líneas 150-175).

**Referencia de verdad:** `app/core/units.py` (`convertir_a_gramos` y `convertir_a_mililitros`),
que usa `app/core/nutrition.py::_calcular_desde_alimento`. Reglas exactas del backend:

| Base del alimento | Unidad del ingrediente | Cantidad en base |
|---|---|---|
| `g` | `g` | `cantidad` |
| `g` | `unidad` o `porcion` | `cantidad * peso_referencia_g` si existe; si no, incompatible |
| `g` | `ml` | incompatible |
| `ml` | `ml` | `cantidad` |
| `ml` | `unidad` o `porcion` | `cantidad * peso_referencia_g` si existe; si no, incompatible |
| `ml` | `g` | incompatible |

Luego: `kcal = kcal_por_100 * cantidad_en_base / 100`.

**Problema actual:** la condición

```js
      if (ing.unidad !== "g" && ing.unidad !== a.unidad_base) {
        desconocido = true;
        continue;
      }
      kcalTotal += (a.kcal_por_100 * ing.cantidad) / 100;
```

(a) acepta `g` sobre un alimento de base `ml` (trata 1 g = 1 ml; el backend lo rechaza), y
(b) marca como desconocido `unidad`/`porcion` aunque el alimento tenga `peso_referencia_g`
(el backend sí lo calcula).

**Cambio 2.1.** Añade esta función a nivel de módulo en `Recetas.jsx`, fuera del componente
y antes de `export default`:

```js
// Replica app/core/units.py: sin densidades inventadas (g y ml no se mezclan).
function cantidadEnBase(ing, alimento) {
  const cantidad = Number(ing.cantidad);
  if (!Number.isFinite(cantidad) || cantidad <= 0) return null;
  if (ing.unidad === alimento.unidad_base) return cantidad;
  if (ing.unidad === "unidad" || ing.unidad === "porcion") {
    const ref = alimento.peso_referencia_g;
    return ref === null || ref === undefined ? null : cantidad * Number(ref);
  }
  return null;
}
```

**Cambio 2.2.** Sustituye el bloque citado arriba por:

```js
      const base = cantidadEnBase(ing, a);
      if (base === null) {
        desconocido = true;
        continue;
      }
      kcalTotal += (a.kcal_por_100 * base) / 100;
```

No cambies nada más de `resumenReceta` (el resultado `{ kcalTotal: null, porPorcion: null, parcial: true }`
para el caso desconocido se mantiene).

**Criterios de aceptación** (con datos de prueba, **no** con `data/` real; usa el arnés de la sección 5 o una carpeta de datos temporal):
- Alimento base `ml` con kcal, usado en receta con unidad `g` → la receta muestra "Cálculo parcial".
- Alimento base `g` con `peso_referencia_g = 50` y `kcal_por_100 = 200`, ingrediente `2 unidad` → aporta 200 kcal (2 × 50 g × 200 / 100).
- Ingrediente `unidad` sobre un alimento **sin** `peso_referencia_g` → "Cálculo parcial".
- Ingrediente `g` sobre alimento base `g` → igual que antes.

**Commit:** `fix(recetas): calcular kcal con las mismas reglas de unidades que el backend`

### Tarea 3. Estado de la IA desactualizado en Ajustes

**Archivo:** `desktop/src/views/Ajustes.jsx`.

**Problema A:** el `useEffect` que llama a `call("probar_proveedor")` al abrir Ajustes (aprox. líneas 161-173)
puede resolverse después de que el usuario pulse "Probar conexión" y sobrescribir el resultado manual.

**Problema B:** `borrarClave` (aprox. línea 319) no vuelve a consultar el proveedor, así que tras borrar
la API key el estado sigue diciendo "disponible".

**Cambio 3.1.** Cambia la primera línea del archivo a
`import { useCallback, useEffect, useRef, useState } from "react";`
y, debajo de `const [estadoIA, setEstadoIA] = useState(null);`, añade:

```js
  const pruebaId = useRef(0);
```

**Cambio 3.2.** Sustituye el efecto completo:

```js
  useEffect(() => {
    let cancelado = false;
    call("probar_proveedor")
      .then((estado) => {
        if (!cancelado) setEstadoIA(estado);
      })
      .catch(() => {});
    return () => {
      cancelado = true;
    };
  }, [refreshKey]);
```

por:

```js
  const refrescarEstadoIA = useCallback(() => {
    const id = ++pruebaId.current;
    call("probar_proveedor")
      .then((estado) => {
        if (id === pruebaId.current) setEstadoIA(estado);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    refrescarEstadoIA();
    return () => {
      pruebaId.current += 1;
    };
  }, [refreshKey, refrescarEstadoIA]);
```

(Conserva el comentario que hay encima del efecto original.)

**Cambio 3.3.** En la función `probar`, sustituye:

```js
      const estado = await call("probar_proveedor", overridesPrueba());
      setEstadoIA(estado);
```

por:

```js
      const id = ++pruebaId.current;
      const estado = await call("probar_proveedor", overridesPrueba());
      if (id === pruebaId.current) setEstadoIA(estado);
```

Deja igual las notificaciones (`notify`) que siguen.

**Cambio 3.4.** En `borrarClave`, justo después de `await cargar();`, añade:

```js
      refrescarEstadoIA();
```

**Criterios de aceptación:**
- Abrir Ajustes y pulsar enseguida "Probar conexión": el estado que queda es el de la prueba manual.
- Con proveedor OpenAI y API key guardada, "Borrar" la clave: el estado de la IA pasa a no disponible sin recargar la app.
- La vista Ajustes sigue abriendo de inmediato, sin esperar a la prueba.

**Commit:** `fix(ajustes): evitar que la prueba automática pise la manual y refrescar tras borrar la clave`

---

## 3. Errores de prioridad baja

### Tarea 4. `Pill` descarta `title` y otros atributos

**Archivo:** `desktop/src/ui.jsx`, función `Pill` (aprox. línea 54).

Sustituye la firma:

```js
export function Pill({ children, tone = "slate", className = "" }) {
```

por:

```js
export function Pill({ children, tone = "slate", className = "", ...rest }) {
```

y en el `<span` que devuelve, añade `{...rest}` como **primer** atributo (antes de `className=`):

```jsx
    <span
      {...rest}
      className={cx(
```

**Aceptación:** al pasar el cursor sobre la píldora "Cálculo parcial" en Recetas aparece el texto
"Falta un ingrediente o una unidad compatible; el total no está completo.".

**Commit:** `fix(ui): Pill reenvía title y atributos al span`

### Tarea 5. Registro: distinguir "sin comidas" de "kcal incompletas"

**Archivo:** `desktop/src/views/Registro.jsx`, gráfico de barras (aprox. líneas 140-207).

Cada fila de `historial` trae `items` (lista), `total` y `error` (ver `app/services/agent_service.py::_resumen_dia`).
Hoy, un día con comidas pero con algún ítem sin kcal (`total.kcal === null`) se pinta igual que un día vacío.

**Cambio 5.1.** Dentro de `filas.map((f, i) => {`, sustituye:

```js
                const sinDatos = f.total?.kcal === null || f.total?.kcal === undefined;
```

por:

```js
                const kcalDesconocida = f.total?.kcal === null || f.total?.kcal === undefined;
                const incompleto = kcalDesconocida && (f.items?.length ?? 0) > 0;
                const sinDatos = kcalDesconocida && !incompleto;
```

**Cambio 5.2.** En el mismo bloque, el texto `detalle` debe quedar:

```js
                const detalle = f.error
                  ? `${f.fecha}: error al calcular`
                  : incompleto
                    ? `${f.fecha}: kcal incompletas`
                    : sinDatos
                      ? `${f.fecha}: sin datos`
                      : `${f.fecha}: ${kcal(valor)} kcal`;
```

**Cambio 5.3.** En la clase de color de la barra, añade el caso `incompleto` con ámbar, entre `f.error` y `sinDatos`:

```js
                        f.error
                          ? "bg-rose-500 dark:bg-rose-400"
                          : incompleto
                            ? "bg-amber-400 dark:bg-amber-500"
                            : sinDatos
                              ? "bg-slate-300 dark:bg-slate-700"
                              : "bg-brand-600 dark:bg-brand-400",
```

**Cambio 5.4.** En la leyenda del gráfico (el bloque que contiene los textos "Sin datos" y "Error"),
añade un elemento "Incompleto" con el mismo formato que "Error", visible solo si existe al menos un día así:

```jsx
              {filas.some((f) => !f.error && (f.total?.kcal ?? null) === null && (f.items?.length ?? 0) > 0) ? (
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-amber-400 dark:bg-amber-500" />
                  Incompleto
                </span>
              ) : null}
```

Colócalo justo antes del bloque condicional de "Error".

No cambies el cálculo de `promedio` ni `conDatos`: los días incompletos siguen fuera del promedio.

**Aceptación:** un día con un ítem cuyo alimento no tiene kcal se ve en ámbar con la etiqueta "kcal incompletas"; un día sin comidas sigue gris con "sin datos".

**Commit:** `fix(registro): marcar en ámbar los días con kcal incompletas`

### Tarea 6. Escape en un `<select>` cierra el modal

**Archivo:** `desktop/src/ui.jsx`, `Modal`, función `onKey`.

Sustituye:

```js
      if (e.key === "Escape") {
        e.preventDefault();
        cerrar.current?.();
        return;
      }
```

por:

```js
      if (e.key === "Escape") {
        if (e.defaultPrevented || e.target?.tagName === "SELECT") return;
        e.preventDefault();
        cerrar.current?.();
        return;
      }
```

**Aceptación:** con el foco en un `<select>` del modal, Escape no cierra el modal; con el foco en un input o un botón, sí lo cierra.

**Commit:** `fix(ui): Escape sobre un select no cierra el modal`
(puede ir en el mismo commit que la Tarea 1 si se prefiere; indícalo en el mensaje).

### Tarea 7. Pestañas de Ajustes con navegación por flechas

**Archivo:** `desktop/src/views/Ajustes.jsx`, bloque `role="tablist"` (aprox. líneas 467-491).

**Cambio 7.1.** Antes del `return` del componente, añade:

```js
  const moverTab = (e) => {
    const ids = TABS.map((t) => t.id);
    const i = ids.indexOf(tab);
    let j = null;
    if (e.key === "ArrowRight") j = (i + 1) % ids.length;
    else if (e.key === "ArrowLeft") j = (i - 1 + ids.length) % ids.length;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = ids.length - 1;
    if (j === null) return;
    e.preventDefault();
    setTab(ids[j]);
    document.getElementById(`tab-${ids[j]}`)?.focus();
  };
```

**Cambio 7.2.** En cada `<button role="tab" ...>` del `TABS.map`, añade estos dos atributos:

```jsx
            tabIndex={tab === t.id ? 0 : -1}
            onKeyDown={moverTab}
```

**Aceptación:** con el foco en una pestaña, ← y → cambian de pestaña y mueven el foco; Inicio/Fin van a la primera/última; Tab desde la pestaña activa salta al panel, no a la siguiente pestaña.

**Commit:** `fix(ajustes): pestañas navegables con flechas según el patrón ARIA`

---

## 4. Limpieza de código (sin cambio de comportamiento)

### Tarea 8. Imports sin usar y anotaciones sin importar en `app/`

Ejecuta:

```powershell
.\.venv\Scripts\python.exe -m ruff check app run.py --select F401 --fix
```

Esto debe quitar exactamente estos imports (verifica con `git diff` que no quita nada más):

| Archivo | Import eliminado |
|---|---|
| `app/agent/interpreter.py` | `ActividadHabitual` |
| `app/core/nutrition.py` | `date` (de `datetime`), `TDEEEstimado` |
| `app/desktop_api.py` | `Path` |
| `app/setup/console.py` | `Objetivo`, `Sexo`, `SetupError`, `SetupResult`, `aplicar_setup`, `Vault` |
| `app/setup/wizard.py` | `Path` |
| `app/storage/vault.py` | `Unidad` |

Si `--fix` intenta eliminar algo que no está en esta tabla, descarta ese cambio concreto.
Ya está comprobado que ninguno de estos nombres se reexporta: `app/agent/loop.py` y `app/main.py`
importan de `app.setup.console` solo funciones `preguntar_*` y `confirmar_o_editar`, que no se tocan.

Después, en `app/core/nutrition.py`, añade `ActividadHabitual` y `Perfil` al import existente de
`app.models.domain` (orden alfabético), para resolver los `F821` de `calcular_balance`:

```python
from app.models.domain import (
    ActividadHabitual,
    Alimento,
    IngredienteReceta,
    ItemComida,
    Perfil,
    Receta,
    RegistroDiario,
    Unidad,
)
```

(`app/models/domain.py` no importa nada de `app.core`, así que no hay import circular.)

**Aceptación:** el comando de lint de la sección 0 solo deja `B905` en `app/core/reports.py:44`
(fuera de alcance, no lo cambies). Las pruebas siguen pasando.

**Commit:** `chore: quitar imports sin usar y tipar calcular_balance`

### Tarea 9. Versión y URL del instalador

1. `app/__init__.py`: cambia `__version__ = "0.1.0"` por `__version__ = "0.2.0"`, que es la de
   `desktop/package.json` e `installer.iss`.
2. `installer.iss`, línea `#define MyAppURL "https://github.com/tu-usuario/NutricionAgent"`:
   **no inventes una URL.** Obtén la real con `git remote get-url origin`. Si es una URL de GitHub,
   conviértela al formato `https://github.com/<usuario>/<repo>` (sin `.git`) y úsala.
   Si no hay remoto o no es de GitHub, no cambies la línea y anótalo en el informe final.

**Commit:** `chore: alinear versión 0.2.0 y URL del instalador`

### Tarea 10 (opcional). Limpieza en `tests/`

Solo si las tareas anteriores están completas:

```powershell
.\.venv\Scripts\python.exe -m ruff check tests --select F401,W291,W292,W293 --fix
```

No toques los avisos `B904` de los tests. Las pruebas deben seguir pasando con el mismo número.

**Commit:** `chore(tests): imports sin usar y saltos de línea finales`

---

## 5. Verificación final y fusión

1. Ejecuta los tres comandos de verificación de la sección 0. Todo en verde; anota el número de pruebas.
2. Ejecuta `npm run build` y abre la app con `.\.venv\Scripts\python.exe -m app.desktop`. Revisa a mano
   los criterios de aceptación de las tareas 1 a 7 en tema claro y oscuro.
   - Para probar sin tocar datos reales existe un arnés con Playwright y una API simulada en
     `C:\Users\renzo\AppData\Local\Temp\opencode\impeccable-nutricion\` (`mock.js`, `shots.mjs`, `check-foco.mjs`).
     Es temporal y puede haber desaparecido; si no está, prueba en la app real **solo leyendo**, o con una
     copia de datos en una carpeta temporal. Nunca edites `data/`.
3. Comprueba que `git status` no muestra cambios en `data/`, `.env` ni `app/web/dist/` (este último está ignorado).
4. Fusiona en `develop` con el mismo estilo del historial:
   ```powershell
   git switch develop
   git merge --no-ff fix/auditoria-develop -m "Fusiona las correcciones de la auditoría de develop"
   ```
5. **No hagas `git push`** sin confirmación explícita del responsable del proyecto.
6. Entrega un informe breve con: tareas hechas, commits (hash y mensaje), número de pruebas,
   resultado del lint, y cualquier tarea omitida o desviación con su motivo.

---

## 6. Fuera de alcance (no hacer)

- Actualizar React, Vite, Tailwind, pywebview, rich o pytest a versiones mayores.
- Cambiar `B905` en `app/core/reports.py` o `B904` en los tests.
- Reempaquetar la app instalada (`pyinstaller`, `installer.iss`) o tocar `E:\NutriAgent\`.
- Añadir CI, cambiar el diseño visual o reescribir componentes.
- Modificar `PRODUCT.md` u otros archivos sin trackear (`.agents/`, `.claude/`, `.codex/`, `.dsh/`, `.opencode/`).
