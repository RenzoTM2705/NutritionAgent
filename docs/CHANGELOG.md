# Changelog

Todas las versiones notables de NutritionAgent.

## [0.5.0] - 2026-12-23

### Añadido

- **Extensiones de salud:** reglas sobre hábitos, preguntas con fecha y ayuda, temas del chat y datos que solo se informan. Manda siempre la cifra del médico. La app no incluye ninguna extensión de salud.
- **Vista Salud**, con una extensión de salud activa: agua, presión, peso, análisis, cafeína, alcohol, ejercicio, fuerza y tabaco, con tendencia, resumen de la semana y borrado completo.
- **Hoja para la consulta** de 30, 90 o 180 días, con tus preguntas, para imprimir o guardar.
- En las recetas que se acercan a un límite: de qué ingrediente viene y cambios concretos ya recalculados.
- Agua y presión escritas en el chat se reconocen sin IA y se guardan al confirmarlas.

### Cambiado

- **Filtro de salud antes de la IA.** Los síntomas de alarma y las preguntas sobre cambiar un fármaco o interpretar un análisis se responden con textos fijos. Si un mensaje parece traer datos de salud y la IA es remota, se pregunta antes de enviarlo.
- Activar una extensión de salud exige leer y aceptar su aviso.
- El panel del día compara la proteína con el límite de la extensión cuando contradice a tu objetivo, y lo explica.
- Un mínimo todavía sin alcanzar hoy aparece «En curso», no «Por debajo».

### Corregido

- Los avisos de límites que se añadían a una respuesta volvían a la IA remota con el historial.

### Aviso

- Los datos de salud se guardan en `05-Salud/` de la bóveda, en texto sin cifrar.
- El filtro reconoce palabras y formas comunes: puede no detectar una frase poco habitual.

## [0.4.0] - 2026-12-23

No se publicó por separado: sus cambios llegan con la 0.5.0.

### Añadido

- **Literatura médica** en las preguntas del chat: Europe PMC y PubMed, gratis y sin clave. Las preguntas de ciencia y salud funcionan aunque no haya clave de Tavily.
- **Modos de investigación** Auto, Web y Profundo, debajo del mensaje.
- Cada fuente muestra el tipo de estudio, el año y si su evidencia es limitada. Se ordenan con reglas de la app; los estudios retractados y las redes sociales se descartan.
- Caché local de estudios y páginas, con botón para borrarla en Configuración → Búsqueda. No guarda las preguntas.
- **Sodio, potasio, fósforo, fibra, azúcares y grasa saturada** en alimentos, recetas, panel del día, reportes y respuestas del agente. Si a alguna comida le falta el dato, se muestra «al menos 900 mg», nunca un total que parezca completo.
- **Código de barras** escrito a mano, en el formulario o en el chat (Open Food Facts).
- **Completar datos:** busca lo que le falta a un alimento guardado y añade solo lo que confirmes. No cambia los valores que ya tenías.
- **Estimación de comidas** en el chat: ingredientes, porciones habituales con fuente (USDA), rango, confianza y una sola pregunta. La tarjeta se edita y recalcula sin IA; al confirmar se guarda como receta estimada.
- **Fotos** de etiquetas (valores para comprobar junto a la imagen) y de platos (solo identifica ingredientes), con modelos que admiten imágenes. No se guardan.
- **Importar recetas** desde texto, enlace, foto, PDF o Word, en Alimentación → Recetas. Todo acaba en el mismo borrador editable: puedes cambiar alimentos, gramos, porciones y pasos. Las cantidades que no están escritas en el original se dejan en blanco, y nada se guarda hasta confirmarlo.
- Las recetas guardan sus **pasos**, el enlace de origen y los ingredientes que **no se pudieron contar**. Si falta alguno, el total dice «al menos X». Los condimentos «al gusto» solo dejan incompletos los minerales.
- Tabla local de 213 alimentos comunes con medidas caseras, de USDA FoodData Central (dominio público).
- **Siguiente paso** tras cada respuesta: hasta tres botones que hacen algo de verdad (registrar una opción con su cantidad, ver el total, investigar más a fondo, importar una receta). Se eligen con reglas, sin gastar IA, y solo aparece lo que tu configuración permite. Si escriben en tu registro, piden confirmación.
- Las sugerencias no se repiten en cinco turnos. Con «×» se ocultan, y tras tres veces ese tipo deja de aparecer.
- **Bienvenida** con tres ejemplos que funcionan con tu configuración, primero los que no has usado. Se pueden ocultar.
- **Extensiones** (`.nutriext`) en Configuración → Extensiones: límites, avisos, preguntas y guía para un caso concreto. Contienen solo datos, nunca código, y se comprueban antes de instalar. Actúan sobre las sugerencias, las estimaciones, las recetas, el panel del día, los reportes y los avisos del chat. Formato en `docs/EXTENSIONES.md`.
- Banco de 90 casos y evaluador del agente (`tools/eval`, `docs/EVALUACION.md`).

### Cambiado

- **Privacidad:** con una IA remota ya no se envían el perfil ni los totales del día. Con un modelo en tu equipo, sí se usan.
- Cada cifra se comprueba contra la fuente que cita su frase. Si no está en ninguna fuente, se quita la frase y se avisa.
- Solo se enlazan las fuentes que la respuesta cita. Si no hay evidencia suficiente, no se enlazan páginas que no tratan la pregunta.
- Al estimar una comida, los ingredientes sin datos quedan señalados en la receta guardada. Antes solo se anotaban y el total parecía completo.
- «¿Qué me falta hoy?» ofrece botones que registran la cantidad exacta; antes enviaban una frase a la IA. Ya no propone comer aceite ni mantequilla solos.
- El interruptor «Sugerencias al abrir el chat» se llama ahora «Sugerencias del asistente» y también apaga los botones de siguiente paso.
- Dependencia nueva: `pypdf`, para leer recetas en PDF.
- El texto de las páginas va delimitado como datos, para que una página no pueda dar órdenes al modelo.

### Aviso

- Un alimento guardado con alguno de los nutrientes nuevos **no se puede abrir con la 0.3.0**. Antes de escribir el primero, la app guarda una copia permanente en `backups/antes-de-nutrientes/`. Los alimentos sin esos datos se guardan igual que antes.
- Lo mismo pasa con las **recetas estimadas, importadas o con pasos**: tras guardar la primera, la 0.3.0 no abre el archivo de recetas. La copia queda en `backups/antes-de-estimaciones/`.

### Corregido

- El agente solo veía los 30 primeros alimentos y las 20 primeras recetas. Ahora ve los relacionados con el mensaje.

## [0.3.0] - 2026-12-16

### Cambiado

- **Nuevo nombre: NutritionAgent** (antes NutricionAgent). Al actualizar, la app copia sola los datos, los ajustes y las claves del llavero de la instalación anterior; no borra nada de la carpeta antigua. Las variables de entorno `NUTRICIONAGENT_*` siguen funcionando como respaldo de las nuevas `NUTRITIONAGENT_*`. El instalador actualiza la versión 0.2.0 y quita sus accesos directos.
- **Rediseño completo** con la identidad de la marca: negro y verde neón, tipografías Inter y Nunito incluidas en la app (sin CDN), tema oscuro por defecto y tema claro revisado.
- **Tres pestañas**: Chat, Alimentación y Configuración.
  - **Chat** es la pantalla principal, al estilo de los asistentes conversacionales, con el avatar animado del agente y el **resumen del día** en un panel lateral plegable (calorías, macros, balance y comidas, con editar y borrar). El historial y los reportes se abren desde ese panel.
  - **Alimentación** reúne Alimentos y Recetas con lista y ficha: valores por 100 g y por unidad, reparto de macros, uso en recetas, desglose por ingrediente y botones para registrar o preguntar al agente.
  - **Configuración** agrupa Perfil, Objetivos, Actividad, Inteligencia artificial, Búsqueda, Apariencia, Datos y Acerca de.
- Nuevo logo, icono, favicon y pantalla de arranque con el banner.
- La interfaz se compila con pnpm.

### Añadido

- **Avatar animado** (Lottie, vectorial y sin dependencias externas) que reacciona a la conversación: saluda, piensa, investiga, habla, celebra un registro y muestra los errores. Respeta «reducir movimiento».
- **Preguntas de nutrición con fuentes** (operación `investigar`): el agente busca en la web, resume con citas numeradas y enlaza cada página. Se quitan las citas a fuentes inexistentes y se avisa de las cifras que no aparecen en las páginas consultadas.
- **Recetas de la web** (operación `buscar_receta_web`): el agente propone la receta con sus ingredientes emparejados con tus alimentos guardados. Cantidades y porciones solo se aceptan si están escritas en la página. Se guarda solo si pulsas «Guardar receta».
- **Sugerencias de qué comer** (operación `sugerir`), calculadas con tus objetivos, alimentos y recetas, sin IA ni internet. Al abrir el chat, si te falta más de una cuarta parte de las calorías del día, aparece una sugerencia; se desactiva en Configuración → Búsqueda.
- **Google AI Studio (Gemini) con solo la clave**, incluidas las claves nuevas que empiezan por `AQ.`. La lista de modelos muestra solo los que sirven para conversar y el modelo por defecto es `gemini-flash-lite-latest`, gratuito y rápido.
- **Aviso de modelo de pago**: al elegir un modelo, la app lo prueba y lo marca con ✓ o como **de pago** (Google: cuota gratuita 0; OpenRouter: sin créditos). También distingue una clave rechazada, el límite gratuito agotado y el proveedor saturado.
- **Investigación más profunda**: búsqueda avanzada de Tavily con el texto completo de cada página (2 créditos por búsqueda) y, con Gemini, lectura de las páginas con la herramienta **URL Context**. Respuestas más completas, con las cifras comprobadas contra la página entera.
- Con la web como **única fuente activa**, la búsqueda de alimentos la usa sin pedirlo aparte.
- **Guardarraíl de tema**: el agente solo atiende alimentación, nutrición, recetas, actividad física y el uso de la app. Los temas ajenos se declinan sin usar la web.

### Corregido

- Al conectar una clave nueva se guardan a la vez la clave, la URL de su proveedor y el modelo. Antes, si fallaba la prueba del modelo, quedaba la clave nueva con la URL anterior y el chat respondía «rechazó la API Key».
- Una clave no se prueba contra la URL guardada de otro proveedor: OpenRouter lista sus modelos sin pedir clave y daba por buena una clave ajena.
- La prueba de un modelo deja margen a los modelos que razonan antes de responder, que antes daban una respuesta vacía.
- Reintentos automáticos cuando el proveedor responde 502 o 503.
- Los errores de USDA ya no muestran la dirección de la consulta, que incluía la API Key.
- Las citas agrupadas («[1, 2]») se separan para que cada una enlace a su fuente.

## [0.2.0] - 2026-12-12

### Añadido

- App de escritorio (React + Vite + Tailwind sobre pywebview) con las vistas Hoy, Registro, Alimentos, Recetas, Asistente y Ajustes, en tema claro y oscuro.
- Proveedores de IA intercambiables desde Ajustes: Ollama, API remota compatible con OpenAI o solo memoria.
- Conexión a una API remota con solo la API Key: la app detecta el proveedor por el prefijo de la clave. También admite servidores locales sin clave.
- API Key guardada en el Administrador de credenciales de Windows (`keyring`).
- Logo de la app en la barra lateral, la pantalla de carga, el favicon y el instalador.
- Búsqueda de valores nutricionales desde el botón **Buscar en internet** del formulario de alimentos o pidiéndosela al asistente (operación `buscar_alimento`). El modelo solo pide la búsqueda; la app la hace y muestra la fuente de cada opción. Fuentes gratuitas:
  - **USDA FoodData Central**, para alimentos genéricos. Funciona sin clave (`DEMO_KEY`) o con una clave gratuita. La app traduce el nombre al inglés con la IA o, si no hay IA, con un diccionario de alimentos comunes, y lo guarda en español.
  - **Open Food Facts**, para productos envasados.
  - **Web con Tavily** (1000 búsquedas al mes gratis), solo cuando se pide con «Buscar también en la web». Un lector sin IA reconoce los formatos habituales de las fichas nutricionales; si hay un proveedor de IA, el modelo lee además las páginas que el lector no entendió. En ambos casos, cada número debe aparecer literalmente en el texto y la conversión a 100 g la hace la app. Si las kcal no cuadran con los macronutrientes, la opción lleva un aviso; cada opción muestra la cita y el enlace, y se quitan los duplicados de un mismo sitio. Funciona también sin IA.
- Memoria del asistente: con cada mensaje se envían al modelo los últimos 6 turnos de la conversación, incluido lo que el usuario hace con los botones. Ahora entiende «agrégalos», «eso» o «lo mismo». Si al buscar se dice la cantidad («188 g de huevos revueltos»), tras guardar el alimento aparece el botón «Registrar 188 g … hoy».
- Ajustes → Búsqueda: activar o desactivar cada fuente y guardar, probar o borrar las claves de USDA y Tavily, que van al llavero de Windows.
- Modal de confirmación propio, con el estilo de la app, en lugar de los cuadros nativos del navegador.
- Los valores nutricionales de un alimento pueden darse para cualquier cantidad (por ejemplo, «30 g: 150 kcal», tal como vienen en la etiqueta); la app los guarda por 100 g o 100 ml. El asistente admite lo mismo, así que el modelo no hace cuentas.

### Cambiado

- Formularios de alimentos y recetas más simples: ya no se pide un ID (se genera a partir del nombre) y el de alimentos deja de pedir marca, fuente y datos extra; esa información puede ir en notas. Los alimentos que ya tenían esos datos los conservan.
- Antes de crear un alimento o una receta con un nombre repetido, la app pregunta.
- La conversación con el asistente se mantiene al cambiar de pestaña, incluido el borrador y la respuesta en curso. En el menú lateral, «Asistente» muestra un indicador mientras responde y un punto cuando hay una respuesta nueva. Para borrarla hay un botón «Limpiar conversación», que no se puede usar mientras el asistente responde.
- Al pulsar «Hoy» en el menú lateral siempre se abre el día actual. Abrir un día desde Registro sigue llevando a esa fecha.
- El ejecutable se abre sin ventana de consola.
- Versión alineada a 0.2.0 en `app/__init__.py`, `desktop/package.json` e `installer.iss`. El instalador apunta a la URL real del repositorio.

### Corregido

- Validación de datos, tolerancia a días con archivos dañados y cambio de día.
- Crear un alimento o una receta con el mismo id que otro ya no lo sobrescribe sin aviso.
- Los avisos de éxito ya no se ven con fondo claro en modo oscuro (faltaba el tono `brand-950`).
- Una confirmación abierta sobre otro modal ya no cierra los dos al pulsar Escape.
- Los mensajes del asistente muestran el nombre del alimento en lugar de su id interno.
- El asistente perdía el hilo entre mensajes («agrégalos» → «¿qué agrego?») porque cada mensaje se enviaba al modelo sin la conversación anterior.
- La búsqueda web fallaba con «El modelo de IA no pudo leer las páginas encontradas» al usar modelos de razonamiento (por ejemplo, `nemotron-3-ultra` en OpenRouter). El modelo escribía su razonamiento, agotaba el límite de 2048 tokens y no llegaba a dar el JSON. Ahora:
  - un lector sin IA lee primero los formatos habituales;
  - el modelo recibe solo las frases con números, con más margen de tokens;
  - la respuesta se interpreta aunque traiga razonamiento o bloques de código;
  - si la IA falla, se muestra lo leído sin IA con un aviso, en lugar de un error.
- Auditoría de `develop` (2026-12-11):
  - Los modales enfocan el primer campo habilitado y no dejan escapar el foco. Escape sobre un `select` ya no los cierra.
  - Las kcal de las recetas usan las mismas reglas de unidades que el backend.
  - La prueba automática del proveedor ya no pisa la manual, y el estado se refresca al borrar la API Key.
  - El gráfico de Registro marca en ámbar los días con kcal incompletas.
  - Las pestañas de Ajustes se navegan con las flechas (patrón ARIA).
  - Se quitaron imports sin usar en `app/` y `tests/`.

## [0.1.0] - 2026-11-13

### Añadido

- Asistente de configuración inicial guiado (perfil, objetivos, actividad).
- Agente conversacional local con Ollama (modelo intercambiable).
- Registro diario de comidas con cálculo de kcal y macros.
- Alta de alimentos y edición de items conversacional.
- Actividad del día y balance energético usando actividad real.
- Reportes diarios, semanales y mensuales en Markdown.
- Bóveda Markdown compatible con Obsidian (opcional).
- Ejecutable Windows (PyInstaller) e instalador (Inno Setup).
- Datos del usuario en `%LOCALAPPDATA%\NutritionAgent\`, independientes del ejecutable.

### Notas

- Ollama es una dependencia externa. Instalación: https://ollama.com/download/windows
- Modelo recomendado: `qwen3:4b-instruct-2507-q4_K_M`.
- Sin firma de código en esta versión.