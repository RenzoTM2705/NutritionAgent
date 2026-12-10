# NutricionAgent

Asistente nutricional local impulsado por IA, con memoria en Markdown y cálculos deterministas en Python.

- **App de escritorio** (React + Tailwind sobre pywebview) y CLI.
- **IA local** vía Ollama o **API remota compatible con OpenAI**, intercambiables desde Ajustes.
- **Memoria** en Markdown (compatible con Obsidian como bóveda independiente).
- **Cálculos** en Python, no en el modelo.
- **Portable**: código y datos separados, sin rutas absolutas en el código.
- **Privado**: los datos se guardan localmente; un proveedor remoto solo se usa si el usuario lo elige.

## Estado

En desarrollo. Fases completadas:

- **Fase 1** — Entorno portable, venv, bóveda inicial, Git.
- **Fase 2** — Cliente Ollama, configuración tipada, errores, pruebas.
- **Fase 3** — Sistema de memoria Markdown: modelos de dominio, almacenamiento atómico, backups, frontmatter, Vault para perfil, objetivos, actividad, alimentos, recetas y registro diario.
- **Fase 4** — Motor nutricional: conversión de unidades, cálculo por item, totales diarios, recetas con ingredientes anidados, BMR (Mifflin-St Jeor), factor de actividad, TDEE y balance energético. Regla estricta: nutrientes desconocidos = `None`, nunca `0`; resultados parciales explícitos.
- **Fase 5** — Configuración inicial, agente conversacional, actividad y reportes.
- **Fase 6** — Proveedores de IA, credenciales en el llavero del sistema y app de escritorio con vistas propias de registros, resúmenes y ajustes.

Distribución:

- Empaquetado sin consola con PyInstaller e instalador con Inno Setup.
- Pendiente: prueba completa en una máquina limpia.

## Requisitos

- Python 3.10+ (probado con 3.12).
- Node.js 18+ y npm (solo para compilar la interfaz).
- Ollama instalado y con al menos un modelo descargado si se usa IA local (probado con `qwen3:4b-instruct-2507-q4_K_M`).
- Windows (inicial). Linux/macOS previstos.

## Estructura

app/        código Python (motor, API de escritorio y backend)
desktop/    interfaz React + Vite + Tailwind
data/       datos del usuario (NO versionado)
docs/       documentación
tests/      pruebas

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

## Instalación para usuarios finales (Windows)

1. Descarga `NutricionAgent-Setup-X.Y.Z.exe` desde GitHub Releases.
2. Ejecuta el instalador. Por defecto se instala en `%LOCALAPPDATA%\Programs\NutricionAgent\`, pero puedes cambiar la carpeta.
3. Si no tienes Ollama, instálalo: https://ollama.com/download/windows
4. Descarga el modelo recomendado: ollama pull qwen3:4b-instruct-2507-q4_K_M
5. Abre NutricionAgent desde el Menú Inicio o el escritorio.
6. Completa el asistente.

### Dónde están tus datos

- Datos del usuario: `%LOCALAPPDATA%\NutricionAgent\data\vault\` (bóveda Markdown).
- Configuración: `%LOCALAPPDATA%\NutricionAgent\data\settings.json` (elegida desde Ajustes).
- Backups: `%LOCALAPPDATA%\NutricionAgent\data\backups\`.
- API Key remota: Administrador de credenciales de Windows (servicio `NutricionAgent`).

Al desinstalar, el instalador pregunta si quieres borrar tus datos. Por defecto, no.

### Modo “solo memoria”

Si Ollama no está instalado o no responde, la app ofrece continuar sin IA. Puedes registrar comidas y actividad; el cálculo funciona igual. Cuando instales Ollama, la IA se habilita.
