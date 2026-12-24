# NutritionAgent

![NutritionAgent](desktop/public/brand/banner.png)

Agente nutricional local impulsado por IA: hablas con él para registrar lo que comes, investigar dudas de nutrición con fuentes y encontrar recetas. Memoria en Markdown y cálculos deterministas en Python.

- **App de escritorio** (React + Tailwind sobre pywebview) centrada en el chat con el agente, y CLI.
- **IA local** vía Ollama o **API remota compatible con OpenAI**, intercambiables desde Configuración.
- **Memoria** en Markdown (compatible con Obsidian como bóveda independiente).
- **Cálculos** en Python, no en el modelo.
- **Portable**: código y datos separados, sin rutas absolutas en el código.
- **Privado**: los datos se guardan localmente; un proveedor remoto solo se usa si el usuario lo elige.

## Descarga

**[Descargar NutritionAgent para Windows (última versión)](https://github.com/RenzoTM2705/NutritionAgent/releases/latest)**: en la página de la release, baja `NutritionAgent-Setup-0.5.0.exe` desde *Assets* y ejecútalo. Los pasos están en [Instalación para usuarios finales](#instalación-para-usuarios-finales-windows).

## Estado

- **Última versión:** [`v0.5.0`](https://github.com/RenzoTM2705/NutritionAgent/releases/tag/v0.5.0) (2026-12-23): literatura médica, estimación de comidas, importación de recetas, fotos, minerales, extensiones y seguimiento de salud.
- **Anteriores:** [`v0.3.0`](https://github.com/RenzoTM2705/NutritionAgent/releases/tag/v0.3.0) (nuevo nombre, rediseño completo centrado en el chat, avatar animado y agente que investiga con fuentes), [`v0.2.0`](https://github.com/RenzoTM2705/NutritionAgent/releases/tag/v0.2.0) (app de escritorio, aún como NutricionAgent) y `v0.1.0` (CLI con instalador para Windows).

Si vienes de la 0.2.0, instala encima: la app copia tus datos, ajustes y claves de la carpeta y el llavero de NutricionAgent, sin borrar nada.

La versión 0.3.0 incluye:

- Motor nutricional: unidades, totales diarios, recetas, BMR (Mifflin-St Jeor), TDEE y balance energético. Los nutrientes desconocidos son `None`, nunca `0`, y los resultados parciales se marcan.
- Memoria en Markdown: perfil, objetivos, actividad, alimentos, recetas, registro diario y reportes, con escritura atómica y backups.
- Agente conversacional que propone operaciones validadas y pide confirmación en las acciones sensibles.
- Proveedores de IA intercambiables (Ollama, API compatible con OpenAI o solo memoria) y API Key guardada en el llavero del sistema. Con Google AI Studio basta la clave: la app lista sus modelos y avisa si eliges uno de pago.
- App de escritorio con tres pestañas: **Chat** (con el avatar animado del agente y el resumen del día al lado), **Alimentación** (alimentos y recetas con su ficha) y **Configuración**. Tema oscuro negro y verde neón, y tema claro.
- Agente que, además de registrar, **responde preguntas de nutrición con fuentes citadas** (leyendo las páginas completas), **propone recetas de la web** emparejadas con tus alimentos y **sugiere qué comer** para llegar a tus objetivos. Solo atiende temas de alimentación, nutrición y actividad física.
- Búsqueda de valores nutricionales en USDA FoodData Central y Open Food Facts y, si se pide, en la web (Tavily, con verificación de cada número), desde la ficha de alimentos o pidiéndoselo al agente.
- Ejecutable sin consola (PyInstaller) e instalador (Inno Setup) con el icono de la app.

Pendiente: probar la instalación completa en una máquina limpia. El historial por fases está en [`docs/ESTADO.md`](docs/ESTADO.md) y los cambios por versión en [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

## Requisitos (versión 0.3.0)

### Para usar la app

| | Requisito |
|---|---|
| Sistema | Windows 10 u 11 de 64 bits. Linux y macOS están previstos. |
| Componentes | Microsoft Edge WebView2, que Windows 10 y 11 ya incluyen. No hace falta instalar Python ni Node. |
| Permisos | Ninguno especial: el instalador funciona sin administrador. |
| Asistente de IA (opcional) | Una de estas opciones:<br>• **Ollama** 0.40 o superior con un modelo descargado. Recomendado: `qwen3:4b-instruct-2507-q4_K_M` (unos 2.5 GB de disco y 4 GB de VRAM recomendados).<br>• Una **API compatible con OpenAI** (OpenAI, OpenRouter, Groq, NVIDIA, Gemini…) con tu API Key.<br>• Ninguna: el modo **Solo memoria** registra y calcula igual, sin asistente. |
| Internet (opcional) | Solo para una API remota, para **buscar alimentos** (USDA, Open Food Facts y, si la activas, la web) y para que el agente **investigue** (Europe PMC, PubMed y Tavily) **o busque recetas** (Tavily). El resto funciona sin conexión. |
| Claves de búsqueda (opcionales, gratuitas) | **USDA**: sin clave funciona con un límite bajo. **Tavily**: necesaria solo para buscar en la web; un proveedor de IA es opcional y amplía lo que se puede leer. Ver [Buscar alimentos en internet](#buscar-alimentos-en-internet). |

### Para desarrollar

- Python 3.10 o superior (probado con 3.12) y las dependencias de `requirements-dev.txt`.
- Node.js 18 o superior y pnpm, para compilar la interfaz (`desktop/`).
- Inno Setup 6 o superior, solo para generar el instalador.

## Estructura

```
app/        código Python (motor, API de escritorio y backend)
desktop/    interfaz React + Vite + Tailwind (desktop/public/brand: logo, avatar y banner)
tools/      scripts de desarrollo: recursos de marca, avatar Lottie y puente HTTP
assets/     icono de la app (nutritionagent.ico), usado por el .exe y el instalador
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
pnpm install
pnpm build
cd ..

La app de escritorio se inicia con:

python -m app.desktop

Para desarrollo de la interfaz con recarga en caliente:

cd desktop
pnpm dev

y en otra terminal:

$env:NUTRITIONAGENT_WEB_URL="http://localhost:5173"
python -m app.desktop

La CLI sigue disponible con `python -m app.main`.

## Proveedores de IA

La app soporta tres modos, seleccionables en **Configuración → Inteligencia artificial**:

- **Ollama (local)** — API HTTP de Ollama. El modelo y sus parámetros se eligen desde la app; `.env` solo aporta valores iniciales.
- **API remota compatible** — cualquier servicio con `POST /chat/completions` (OpenAI, OpenRouter, NVIDIA NIM, Groq, LM Studio, vLLM…). La URL base y el modelo se configuran en Configuración.
- **Solo memoria** — sin asistente; los registros y cálculos siguen funcionando.

La API Key remota se guarda en el Administrador de credenciales de Windows mediante `keyring`; nunca en `.env` ni en `settings.json`. Como respaldo puede definirse `NUTRITIONAGENT_API_KEY` (o `OPENAI_API_KEY`) en el entorno.

Si el proveedor no responde, la app lo detecta y avisa. No descarga modelos automáticamente.

### Conectar un modelo solo con la API Key

1. Abre **Configuración → Inteligencia artificial** y elige **API remota compatible**.
2. Pega la **API Key** y pulsa **Conectar**.
3. La app reconoce el proveedor por el prefijo de la clave (OpenAI, OpenRouter, NVIDIA, Groq, xAI, Gemini…), rellena la URL base, propone un modelo de la lista real del proveedor y guarda la clave, la URL y el modelo juntos.
4. Revisa el modelo (puedes cambiarlo o escribirlo a mano). Al elegir uno de la lista, la app lo prueba: ✓ si responde, **de pago** si tu plan no lo incluye.

### Google AI Studio (Gemini) gratis

Las claves de [Google AI Studio](https://aistudio.google.com/apikey) (empiezan por `AIza` o `AQ.`) se conectan con **Conectar**. La lista muestra solo los modelos para conversar y el modelo por defecto es `gemini-flash-lite-latest`, gratuito y rápido (1–3 s por respuesta).

- Si eliges un modelo que tu plan gratuito no cubre (por ejemplo `gemini-pro-latest` o los `gemini-3.1-pro`), la app lo marca como **de pago** y explica que elijas uno «flash» o «flash-lite» o actives la facturación.
- Si superas el límite gratuito por minuto o por día, el mensaje lo dice: basta con esperar.
- Si Google está saturado (HTTP 503), la app reintenta sola antes de mostrar el aviso.
- `gemini-flash-latest` también es gratuito, pero razona antes de responder y tarda unos 40 s por mensaje.

Si la clave es de un proveedor no reconocido, abre **Configuración avanzada** y escribe la URL base. El modelo también puede escribirse manualmente.

La clave también puede definirse por entorno antes de abrir la app:

```powershell
$env:NUTRITIONAGENT_API_KEY="tu-clave"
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

Un alimento sin kcal ni macros no se puede calcular. Para completarlo, la app consulta fuentes gratuitas, de la más fiable a la menos:

| Fuente | Para qué sirve | Clave | Límite gratuito |
|---|---|---|---|
| [USDA FoodData Central](https://fdc.nal.usda.gov) | Alimentos genéricos (arroz, palta, pollo, quinua…). Base oficial de dominio público. | Opcional ([conseguirla](https://fdc.nal.usda.gov/api-key-signup)) | 30 consultas/hora sin clave (`DEMO_KEY`); 1000/hora con tu clave |
| [Open Food Facts](https://world.openfoodfacts.org) | Productos envasados con marca y código de barras. | No | Uso razonable |
| Web con [Tavily](https://www.tavily.com) | Platos caseros, preparaciones locales, productos de restaurante. | Sí ([crear cuenta](https://app.tavily.com/home)) | 1000 búsquedas al mes, sin tarjeta |

USDA y Open Food Facts se consultan **a la vez**. La web se usa cuando la pides con **Buscar también en la web**, porque consume tu cuota, o siempre si es la **única fuente activa** en Configuración → Búsqueda.

**Cómo se usa:**

- **Desde el formulario:** escribe el nombre, pulsa **Buscar en internet** y elige **Usar** en la opción que coincida. El formulario se rellena (valores por 100 g o 100 ml, y la fuente en notas) y tú revisas antes de guardar. Si no aparece, pulsa **Buscar también en la web**.
- **Desde el asistente:** “busca las calorías de la quinua”, o registra un alimento que no tengas. Para la web, pídelo expresamente (“búscalo en la web”) o usa el botón bajo los resultados. Cada opción tiene un botón **Guardar**.
- **Claves y fuentes:** en **Configuración → Búsqueda** activas o desactivas cada fuente y guardas, pruebas o borras las claves. Se guardan en el Administrador de credenciales de Windows. También se pueden definir por entorno con `NUTRITIONAGENT_API_KEY_USDA` y `NUTRITIONAGENT_API_KEY_TAVILY`; la clave de la IA nunca se envía a estas fuentes.

**Código de barras.** Escríbelo en el formulario o en el chat; se consulta en Open Food Facts. Si algún número está mal copiado, la app lo detecta y avisa.

**Completar datos.** En la ficha de un alimento guardado, este botón busca lo que le falta (sodio, potasio, fósforo, fibra…). Eliges la opción y los datos que quieres añadir; los valores que ya tenías no cambian. Si las calorías no se parecen a las tuyas, avisa de que puede ser otro alimento.

**Datos que faltan.** Pocas etiquetas traen potasio o fósforo. Un total al que le faltan comidas se muestra como «al menos 900 mg», porque el valor real puede ser mayor.

**USDA está en inglés.** La app traduce el nombre con el proveedor de IA, o con un diccionario de alimentos comunes (incluidos varios peruanos) si estás en modo Solo memoria. El alimento se guarda con tu nombre en español.

**Por qué la IA no busca por su cuenta.** Un modelo, sobre todo uno pequeño y local, puede inventar números. Por eso:

- Con USDA y Open Food Facts la IA no interviene: los valores salen tal cual de la base de datos.
- En la web, la lectura tiene dos pasos:
  1. **Un lector sin IA** reconoce los formatos habituales de las fichas nutricionales, en español e inglés. Por ejemplo, «350 calories, 40 g carbs, 18 g protein and 12 g fat per 1 Serving (~200g)» o «Por cada 100 g: 165 kcal; proteínas 4,2 g…».
  2. **Si tienes un proveedor de IA**, el modelo lee solo las páginas que el lector no entendió, recortadas a las frases con números.

  Venga de donde venga cada valor, la app **comprueba que cada número aparezca literalmente en el texto** y que la cantidad de referencia (por ejemplo, 250 g) esté en la página, y hace ella misma la conversión a 100 g. Si las kcal no cuadran con 4·proteína + 4·carbohidratos + 9·grasa, la opción lleva un aviso. Cada opción web muestra la cita y el enlace, y se quitan los duplicados de un mismo sitio.
- La búsqueda web solo necesita la clave de Tavily. Sin proveedor de IA (modo Solo memoria) funciona con el lector; con IA encuentra más.

**Si aparece «el modelo no devolvió los datos en JSON».** Pasa con los modelos de *razonamiento* (por ejemplo, `nvidia/nemotron-3-ultra` en OpenRouter): escriben su razonamiento antes de responder y pueden agotar el límite de tokens sin llegar a dar el JSON. La app ya les pide una respuesta directa y les da más margen. Si aun así pasa, sigues viendo lo que leyó el lector sin IA, con un aviso. Para leer más páginas, elige en **Configuración → Inteligencia artificial** un modelo que no sea de razonamiento.

**¿Y Google?** Su API de búsqueda está cerrada a clientes nuevos y deja de funcionar el 1 de enero de 2027, y extraer sus resultados de otra forma incumple sus condiciones. Por eso la app usa Tavily.

Si no hay conexión o una fuente no responde, la app lo indica por fuente, muestra lo que sí encontró y puedes escribir los valores a mano.

## Qué puede hacer el agente

Además de registrar comidas y actividad, el agente del **Chat**:

- **Responde preguntas de nutrición con fuentes** («¿cuánta proteína necesito?», «¿la creatina es segura?»). Busca estudios y guías en **Europe PMC** y **PubMed** y páginas web con Tavily, y responde con citas numeradas. De cada fuente ves el tipo de estudio, el año y si su evidencia es limitada. Si una cifra no está en ninguna fuente, la app quita la frase y lo avisa. Si no hay evidencia suficiente, lo dice.
- **Busca recetas en la web** («busca una receta de ceviche»). Lee la receta completa y muestra los ingredientes emparejados con tus alimentos guardados; las cantidades solo se aceptan si están escritas en la página. La receta se guarda solo si pulsas **Guardar receta**.
- **Sugiere qué comer** («¿qué me falta hoy?») con tus objetivos, alimentos y recetas. Esto lo calcula la app, sin IA ni internet. Cada opción lleva un botón para registrarla, con confirmación. Al abrir el chat, si te falta más de una cuarta parte de las calorías del día, aparece una sugerencia.
- **Propone el siguiente paso** con hasta tres botones tras cada respuesta, según lo que tengas configurado. No gastan IA. Con «×» los ocultas (a la tercera vez, ese tipo no vuelve) y se apagan del todo en **Configuración → Búsqueda → Sugerencias del asistente**.

- **Estima platos sin etiqueta** («almorcé arroz con pollo y ensalada»). Muestra ingredientes, cantidades supuestas, un rango de kcal y una sola pregunta, la que más lo precisa. Puedes cambiar los gramos y se recalcula al momento, sin IA. Los valores salen de tus alimentos o de USDA, nunca de la memoria del modelo. Se guarda como receta «Estimada» solo si lo confirmas.
- **Lee fotos**, si el modelo admite imágenes. De una etiqueta saca los valores, y los compruebas junto a la foto antes de guardarlos. De un plato solo identifica los ingredientes: los gramos los confirmas tú.

- **Importa tus recetas** en **Alimentación → Recetas → Importar receta**: pega el texto, un enlace, una foto, un PDF o un Word (`.docx`). La IA solo separa la receta en ingredientes y pasos; la app comprueba que cada cantidad esté escrita en el original y calcula los valores. En una foto no puede comprobarlo, así que la muestra al lado para que compares. Revisas el borrador, corriges lo que haga falta y confirmas. La opción de foto solo aparece si el modelo activo lee imágenes. Límites: 10 MB y 20 páginas; un PDF escaneado se importa como foto.

- **Admite extensiones** en **Configuración → Extensiones**: paquetes de datos con límites y avisos para un caso concreto (por ejemplo, un máximo de sodio). Se calculan en tu equipo y nada de ellos se envía a la IA. Cómo crear una: [`docs/EXTENSIONES.md`](docs/EXTENSIONES.md).
- **Registra datos de salud**, solo con una extensión de salud activa: agua, presión, peso, análisis y hábitos, cambios para las recetas y una hoja para la consulta. Manda la cifra de tu médico y no sustituye la atención médica. La app no incluye ninguna extensión de salud.

Las estimaciones son orientativas: frente a platos de referencia de USDA, el error habitual fue del 15 % si se indicaba el peso total y mucho mayor si no (`docs/EVALUACION.md`).

Solo atiende alimentación, nutrición, recetas, actividad física y el uso de la app: los temas ajenos los declina sin buscar en internet. Investigar y buscar recetas necesitan un proveedor de IA. Las recetas y las páginas web necesitan además la clave gratuita de Tavily; la literatura médica funciona sin clave.

**Cómo investiga.** Debajo del mensaje eliges el modo:

| Modo | Dónde busca | Límites |
|---|---|---|
| **Auto** | Preguntas de ciencia y salud, en literatura médica y web; las prácticas, en la web | 2 búsquedas, 5 fuentes, 30 s buscando |
| **Web** | Solo páginas web | 2 búsquedas, 5 fuentes, 30 s buscando |
| **Profundo** | Todo, con consultas extra que propone la IA | 6 búsquedas, 10 fuentes, 90 s buscando |

- Las fuentes se ordenan por tipo de estudio (guía, revisión sistemática, ensayo, observacional), año, si se hizo en personas y cuánto tratan la pregunta. Lo decide la app, no el modelo. Los estudios retractados y las redes sociales se descartan.
- Cada búsqueda web usa la búsqueda **avanzada** de Tavily, que trae el texto de la página y gasta 2 créditos en lugar de 1: Auto y Web gastan 2; Profundo, hasta 6.
- Con **Google Gemini**, si falta el texto completo de alguna página, el modelo la abre con la herramienta **URL Context**.
- De los estudios se lee el resumen, no el artículo completo.
- Lo encontrado se guarda en tu equipo (30 días los estudios, 7 las páginas) para no repetir búsquedas. Tus preguntas no se guardan ahí. Se borra en **Configuración → Búsqueda**.

**¿Depende del modelo?** En parte. Las fuentes las encuentran los buscadores, aunque el modelo propone las palabras clave en inglés. Lo bien que se resumen, se citan y se extraen las recetas sí depende: un modelo pequeño o local entiende menos texto y se equivoca más con el formato. Las comprobaciones de la app (cifras y cantidades presentes en la página) son las mismas con cualquier modelo.

## Memoria del asistente

El asistente recuerda lo último que hablaste. Por eso entiende mensajes como «agrégalos», «eso» o «lo mismo» que se refieren a algo anterior:

> **Tú:** busca la tabla nutricional de 188 g de huevos revueltos
> *(guardas una opción con el botón **Guardar**)*
> **Tú:** agrégalos → registra 188 g de Huevos revueltos

- Con cada mensaje se envían al modelo los **últimos 6 turnos**, recortados a unos 300 caracteres cada uno. Son pocos a propósito: un modelo local pequeño se pierde si el texto crece demasiado.
- La memoria incluye lo que haces con los botones (guardar un alimento, registrar una cantidad), aunque eso no pase por el modelo.
- Si al buscar dices cuánto comiste («188 g de…»), después de guardar el alimento aparece el botón **«Registrar 188 g de … hoy»**. Registra directamente, sin depender de que el modelo entienda la referencia.
- La memoria dura lo que dura la conversación: **Limpiar conversación** la borra, y al cerrar la app se pierde.

## Bóveda Markdown

La bóveda por defecto está en data/vault/. Puede abrirse en Obsidian como bóveda independiente. Si el usuario prefiere otra ubicación, se configura con NUTRITIONAGENT_DATA_DIR en .env. La bóveda personal del usuario nunca se toca.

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
pnpm install
pnpm build
cd ..

.\.venv\Scripts\python.exe -m PyInstaller nutritionagent.spec --noconfirm

El resultado queda en `dist\NutritionAgent\`. Para generar el instalador
(requiere Inno Setup 6+):

iscc installer.iss

El instalador se crea en `dist\NutritionAgent-Setup-X.Y.Z.exe`.

El ejecutable abre la app de escritorio. Para usar la CLI desde el mismo
binario, define `NUTRITIONAGENT_CLI=1` en el entorno.

## Privacidad

data/ (bóveda y backups) está excluido de Git.

.env y settings.json con datos personales no se versionan; en el ejecutable
viven en `%LOCALAPPDATA%\NutritionAgent`.

Por defecto no se envía nada a servicios externos. Si se elige un proveedor remoto, la app avisa y pide aceptación: el texto necesario para interpretar la petición (alimentos, recetas y comidas del día) se envía a ese proveedor. El perfil y los totales solo se incluyen si el modelo funciona en tu equipo. La API Key vive en el llavero del sistema.

La búsqueda de alimentos solo se hace cuando la pides, con el botón **Buscar en internet** o al pedírsela al asistente:

- A USDA FoodData Central y a Open Food Facts solo se envía el nombre o el código de barras buscado (a USDA, solo el nombre, traducido al inglés), sin datos personales ni registros. Si traduce la IA, el nombre también pasa por tu proveedor de IA.
- La búsqueda web, que solo se hace si la pides, envía el nombre a Tavily. Después, los fragmentos de las páginas encontradas se envían a tu proveedor de IA para leerlos: si es Ollama, todo queda en tu equipo; si es una API remota, salen hacia ella.
- Cuando el agente investiga una pregunta o busca una receta, envía a Tavily solo la pregunta o el nombre del plato, y a Europe PMC y PubMed unas palabras clave en inglés; nunca tus registros ni tu perfil. Si escribes datos de salud en la pregunta, pueden salir con ella. Al importar una receta, su texto o su foto van a tu proveedor de IA: no subas recetas médicas ni documentos con datos personales. Los enlaces se abren desde tu equipo, solo si son páginas públicas; el archivo o la foto no se guardan. El texto de las páginas encontradas va a tu proveedor de IA; con Gemini, Google puede abrir además esas páginas para leerlas (URL Context). Las sugerencias de qué comer se calculan en tu equipo.

- Las fotos se envían a tu proveedor de IA solo cuando eliges qué contienen; con Ollama no salen del equipo. Antes se reducen y se les quitan los metadatos (lugar, fecha, dispositivo). NutritionAgent no las guarda, pero un proveedor remoto puede conservarlas según sus condiciones: evita que salgan personas o documentos.

## Instalación para usuarios finales (Windows)

1. Descarga `NutritionAgent-Setup-X.Y.Z.exe` desde la [última release](https://github.com/RenzoTM2705/NutritionAgent/releases/latest) (sección *Assets*). Si quieres comprobar el archivo, compara `(Get-FileHash .\NutritionAgent-Setup-X.Y.Z.exe).Hash` con el SHA256 que figura en la release.
   - Windows puede mostrar «Windows protegió tu PC» porque el instalador no está firmado. Pulsa **Más información → Ejecutar de todas formas**.
   - Si ya tienes una versión anterior, el instalador nuevo la actualiza en la misma carpeta y conserva tus datos.
2. Ejecuta el instalador. No pide permisos de administrador. Por defecto se instala en `%LOCALAPPDATA%\Programs\NutritionAgent\`, pero puedes cambiar la carpeta. Si quieres, crea un acceso directo en el escritorio.
3. Al terminar, el instalador ofrece abrir la app y, como opción desmarcada, descargar Ollama.
4. Si vas a usar IA local, instala Ollama (https://ollama.com/download/windows) y descarga el modelo recomendado:

   ```powershell
   ollama pull qwen3:4b-instruct-2507-q4_K_M
   ```

5. Abre NutritionAgent desde el Menú Inicio o el escritorio.

### Primer uso

1. Al abrir la app aparece el banner con «Preparando a tu agente…» y luego el **Chat**, con el resumen del día a la derecha. Sin perfil, el resumen no puede estimar el gasto diario.
2. En **Configuración → Perfil** completa tus datos. Revisa también **Objetivos** y **Actividad**. Con eso la app calcula el BMR, el TDEE y el balance del día.
3. En **Configuración → Inteligencia artificial** elige el proveedor: **Ollama (local)**, **API remota compatible** (con tu API Key) o **Solo memoria**. Usa **Probar** para comprobar la conexión antes de guardar.
4. La base de alimentos empieza vacía. En **Alimentación → Alimentos → Nuevo alimento** basta con el nombre y los valores de la etiqueta para la cantidad que indique (por ejemplo, 30 g); la app los guarda por 100 g. Si no tienes los valores, pulsa **Buscar en internet** y elige una de las opciones de USDA u Open Food Facts. Para platos caseros, configura antes tu clave gratuita de Tavily en **Configuración → Búsqueda** y usa **Buscar también en la web**. También puedes pedírselo al agente en el **Chat** (“busca las calorías de la quinua”) y luego registrar lo que comes (“almorcé 150 g de quinua”). Las acciones sensibles piden confirmación.
5. Crea recetas en **Alimentación → Recetas** (o pide al agente que busque una) y revisa tu evolución con **Ver historial**, en el resumen del día.

### Dónde están tus datos

- Datos del usuario: `%LOCALAPPDATA%\NutritionAgent\data\vault\` (bóveda Markdown).
- Ajustes de la app: `%LOCALAPPDATA%\NutritionAgent\settings.json` (se editan desde Configuración).
- Valores iniciales: `%LOCALAPPDATA%\NutritionAgent\.env` (lo crea el instalador a partir de `.env.example`).
- Backups: `%LOCALAPPDATA%\NutritionAgent\data\backups\`. Se borran a los 7 días, salvo `antes-de-nutrientes`, la última copia de los alimentos que abre la 0.3.0.
- API Key remota: Administrador de credenciales de Windows (servicio `NutritionAgent`).

Al desinstalar, el instalador pregunta si quieres borrar tus datos. Por defecto, no.

### Modo “solo memoria”

Si no tienes Ollama ni una API remota, elige **Solo memoria** en **Configuración → Inteligencia artificial**. El asistente queda desactivado, pero puedes registrar comidas y actividad desde las vistas, y los cálculos funcionan igual. Cuando tengas un proveedor disponible, selecciónalo en Configuración.
