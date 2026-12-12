# NutricionAgent

Asistente nutricional local impulsado por IA, con memoria en Markdown y cálculos deterministas en Python.

- **App de escritorio** (React + Tailwind sobre pywebview) y CLI.
- **IA local** vía Ollama o **API remota compatible con OpenAI**, intercambiables desde Ajustes.
- **Memoria** en Markdown (compatible con Obsidian como bóveda independiente).
- **Cálculos** en Python, no en el modelo.
- **Portable**: código y datos separados, sin rutas absolutas en el código.
- **Privado**: los datos se guardan localmente; un proveedor remoto solo se usa si el usuario lo elige.

## Estado

- **Publicada:** `v0.1.0` (CLI con asistente de configuración e instalador para Windows).
- **En desarrollo (`develop`):** `0.2.0`, con la app de escritorio.

La versión 0.2.0 incluye:

- Motor nutricional: unidades, totales diarios, recetas, BMR (Mifflin-St Jeor), TDEE y balance energético. Los nutrientes desconocidos son `None`, nunca `0`, y los resultados parciales se marcan.
- Memoria en Markdown: perfil, objetivos, actividad, alimentos, recetas, registro diario y reportes, con escritura atómica y backups.
- Agente conversacional que propone operaciones validadas y pide confirmación en las acciones sensibles.
- Proveedores de IA intercambiables (Ollama, API compatible con OpenAI o solo memoria) y API Key guardada en el llavero del sistema.
- App de escritorio con las vistas Hoy, Registro, Alimentos, Recetas, Asistente y Ajustes, en tema claro y oscuro, con el logo de la app.
- Búsqueda de valores nutricionales en Open Food Facts, desde el formulario de alimentos o pidiéndoselo al asistente.
- Ejecutable sin consola (PyInstaller) e instalador (Inno Setup) con el icono de la app.

Pendiente: probar la instalación completa en una máquina limpia. El historial por fases está en [`docs/ESTADO.md`](docs/ESTADO.md) y los cambios por versión en [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

## Requisitos (versión 0.2.0)

### Para usar la app

| | Requisito |
|---|---|
| Sistema | Windows 10 u 11 de 64 bits. Linux y macOS están previstos. |
| Componentes | Microsoft Edge WebView2, que Windows 10 y 11 ya incluyen. No hace falta instalar Python ni Node. |
| Permisos | Ninguno especial: el instalador funciona sin administrador. |
| Asistente de IA (opcional) | Una de estas opciones:<br>• **Ollama** 0.40 o superior con un modelo descargado. Recomendado: `qwen3:4b-instruct-2507-q4_K_M` (unos 2.5 GB de disco y 4 GB de VRAM recomendados).<br>• Una **API compatible con OpenAI** (OpenAI, OpenRouter, Groq, NVIDIA, Gemini…) con tu API Key.<br>• Ninguna: el modo **Solo memoria** registra y calcula igual, sin asistente. |
| Internet (opcional) | Solo para una API remota y para **buscar alimentos** en Open Food Facts. El resto funciona sin conexión. |

### Para desarrollar

- Python 3.10 o superior (probado con 3.12) y las dependencias de `requirements-dev.txt`.
- Node.js 18 o superior y npm, para compilar la interfaz (`desktop/`).
- Inno Setup 6 o superior, solo para generar el instalador.

## Estructura

```
app/        código Python (motor, API de escritorio y backend)
desktop/    interfaz React + Vite + Tailwind (desktop/public: logo y favicon)
assets/     icono de la app (nutricionagent.ico), usado por el .exe y el instalador
data/       datos del usuario (NO versionado)
docs/       documentación
tests/      pruebas
```

## Instalación (desarrollo)

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env

cd desktop
npm install
npm run build
cd ..

La app de escritorio se inicia con:

python -m app.desktop

Para desarrollo de la interfaz con recarga en caliente:

cd desktop
npm run dev

y en otra terminal:

$env:NUTRICIONAGENT_WEB_URL="http://localhost:5173"
python -m app.desktop

La CLI sigue disponible con `python -m app.main`.

## Proveedores de IA

La app soporta tres modos, seleccionables en **Ajustes → Inteligencia artificial**:

- **Ollama (local)** — API HTTP de Ollama. El modelo y sus parámetros se eligen desde la app; `.env` solo aporta valores iniciales.
- **API remota compatible** — cualquier servicio con `POST /chat/completions` (OpenAI, OpenRouter, NVIDIA NIM, Groq, LM Studio, vLLM…). La URL base y el modelo se configuran en Ajustes.
- **Solo memoria** — sin asistente; los registros y cálculos siguen funcionando.

La API Key remota se guarda en el Administrador de credenciales de Windows mediante `keyring`; nunca en `.env` ni en `settings.json`. Como respaldo puede definirse `NUTRICIONAGENT_API_KEY` (o `OPENAI_API_KEY`) en el entorno.

Si el proveedor no responde, la app lo detecta y avisa. No descarga modelos automáticamente.

### Conectar un modelo solo con la API Key

1. Abre **Ajustes → Inteligencia artificial** y elige **API remota compatible**.
2. Pega la **API Key** y pulsa **Conectar**.
3. La app reconoce el proveedor por el prefijo de la clave (OpenAI, OpenRouter, NVIDIA, Groq, xAI, Gemini…), rellena la URL base y propone un modelo de la lista real del proveedor.
4. Revisa el modelo (puedes cambiarlo o escribirlo a mano) y guarda.

Si la clave es de un proveedor no reconocido, abre **Configuración avanzada** y escribe la URL base. El modelo también puede escribirse manualmente.

La clave también puede definirse por entorno antes de abrir la app:

```powershell
$env:NUTRICIONAGENT_API_KEY="tu-clave"
```

### Servidores locales sin clave

LM Studio, vLLM y el propio Ollama en modo OpenAI no suelen pedir clave:

1. Elige **API remota compatible**.
2. Abre **Configuración avanzada** y usa la URL local, por ejemplo `http://localhost:11434/v1` para Ollama o `http://localhost:1234/v1` para LM Studio.
3. Escribe el modelo instalado.
4. **Desmarca** “Este servidor requiere API Key”.
5. Prueba la conexión y guarda.

Con Ollama también puedes seguir usando el modo **Ollama (local)**, que es el recomendado si el modelo corre en tu equipo.

## Buscar alimentos en internet

Un alimento sin kcal ni macros no se puede calcular. Para completarlo, la app consulta [Open Food Facts](https://world.openfoodfacts.org), una base de datos abierta, sin API Key, con productos envasados y alimentos genéricos:

- **Desde el formulario:** escribe el nombre, pulsa **Buscar en internet** y elige **Usar** en la opción que coincida. El formulario se rellena (valores por 100 g o 100 ml, y la marca y el código en notas) y tú revisas antes de guardar.
- **Desde el asistente:** “busca las calorías de la Inca Kola”, o registra un alimento que no tengas. El asistente muestra las opciones y cada una tiene un botón **Guardar**.

El modelo de IA no navega ni escribe valores nutricionales: solo pide la búsqueda. La app hace la consulta y muestra la fuente de cada opción, porque un modelo, sobre todo uno pequeño y local, puede inventar números. Si no hay conexión o el servicio no responde, la app lo avisa y puedes escribir los valores a mano.

## Bóveda Markdown

La bóveda por defecto está en data/vault/. Puede abrirse en Obsidian como bóveda independiente. Si el usuario prefiere otra ubicación, se configura con NUTRICIONAGENT_DATA_DIR en .env. La bóveda personal del usuario nunca se toca.

Formatos internos (no requieren edición manual):

Perfil, objetivos y actividad: frontmatter YAML simple.

Alimentos y recetas: secciones Markdown con bloques YAML.

Registro diario: frontmatter + lista plana de items en secciones Markdown.

Todas las escrituras son atómicas. Antes de sobrescribir se guarda un backup en data/backups/<fecha>/....

## Pruebas

python -m pytest tests -q

Las pruebas no usan red y trabajan sobre directorios temporales. Cubren
motor nutricional, almacenamiento, agente, reportes, API de escritorio y
asistente de configuración.

## Empaquetado (Windows)

La app de escritorio usa pywebview, que en Windows necesita Microsoft Edge
WebView2. Windows 10 y 11 lo incluyen de serie; si el equipo no lo tiene,
instala el runtime desde
https://developer.microsoft.com/microsoft-edge/webview2/ antes de abrir el
ejecutable.

Compila primero la interfaz y después el ejecutable sin consola:

cd desktop
npm install
npm run build
cd ..

.\.venv\Scripts\python.exe -m PyInstaller nutricionagent.spec --noconfirm

El resultado queda en `dist\NutricionAgent\`. Para generar el instalador
(requiere Inno Setup 6+):

iscc installer.iss

El instalador se crea en `dist\NutricionAgent-Setup-X.Y.Z.exe`.

El ejecutable abre la app de escritorio. Para usar la CLI desde el mismo
binario, define `NUTRICIONAGENT_CLI=1` en el entorno.

## Privacidad

data/ (bóveda y backups) está excluido de Git.

.env y settings.json con datos personales no se versionan; en el ejecutable
viven en `%LOCALAPPDATA%\NutricionAgent`.

Por defecto no se envía nada a servicios externos. Si se elige un proveedor remoto, la app avisa y pide aceptación: el texto necesario para interpretar la petición (perfil, alimentos y registros) se envía a ese proveedor. La API Key vive en el llavero del sistema.

La búsqueda de alimentos solo se hace cuando la pides, con el botón **Buscar en internet** o al pedírsela al asistente. A [Open Food Facts](https://world.openfoodfacts.org) solo se envía el nombre buscado, sin datos personales ni registros.

## Instalación para usuarios finales (Windows)

1. Descarga `NutricionAgent-Setup-X.Y.Z.exe` desde GitHub Releases.
2. Ejecuta el instalador. No pide permisos de administrador. Por defecto se instala en `%LOCALAPPDATA%\Programs\NutricionAgent\`, pero puedes cambiar la carpeta. Si quieres, crea un acceso directo en el escritorio.
3. Al terminar, el instalador ofrece abrir la app y, como opción desmarcada, descargar Ollama.
4. Si vas a usar IA local, instala Ollama (https://ollama.com/download/windows) y descarga el modelo recomendado:

   ```powershell
   ollama pull qwen3:4b-instruct-2507-q4_K_M
   ```

5. Abre NutricionAgent desde el Menú Inicio o el escritorio.

### Primer uso

1. Al abrir la app aparece el logo con “Iniciando el backend…” y luego la vista **Hoy**. Sin perfil, Hoy muestra “Sin perfil configurado” y no puede estimar el gasto diario.
2. En **Ajustes → Perfil** completa tus datos. Revisa también **Objetivos** y **Actividad**. Con eso la app calcula el BMR, el TDEE y el balance del día.
3. En **Ajustes → Inteligencia artificial** elige el proveedor: **Ollama (local)**, **API remota compatible** (con tu API Key) o **Solo memoria**. Usa **Probar** para comprobar la conexión antes de guardar.
4. La base de alimentos empieza vacía. En **Alimentos → Nuevo alimento** basta con el nombre y los valores de la etiqueta para la cantidad que indique (por ejemplo, 30 g); la app los guarda por 100 g. Si no tienes los valores, pulsa **Buscar en internet** y elige una de las opciones de Open Food Facts. También puedes pedírselo al **Asistente** (“busca las calorías de la quinua”) y luego registrar lo que comes (“almorcé 150 g de quinua”). Las acciones sensibles piden confirmación.
5. Crea **Recetas** para reutilizar combinaciones y revisa tu evolución en **Registro**.

### Dónde están tus datos

- Datos del usuario: `%LOCALAPPDATA%\NutricionAgent\data\vault\` (bóveda Markdown).
- Ajustes de la app: `%LOCALAPPDATA%\NutricionAgent\settings.json` (se editan desde Ajustes).
- Valores iniciales: `%LOCALAPPDATA%\NutricionAgent\.env` (lo crea el instalador a partir de `.env.example`).
- Backups: `%LOCALAPPDATA%\NutricionAgent\data\backups\`.
- API Key remota: Administrador de credenciales de Windows (servicio `NutricionAgent`).

Al desinstalar, el instalador pregunta si quieres borrar tus datos. Por defecto, no.

### Modo “solo memoria”

Si no tienes Ollama ni una API remota, elige **Solo memoria** en **Ajustes → Inteligencia artificial**. El asistente queda desactivado, pero puedes registrar comidas y actividad desde las vistas, y los cálculos funcionan igual. Cuando tengas un proveedor disponible, selecciónalo en Ajustes.
