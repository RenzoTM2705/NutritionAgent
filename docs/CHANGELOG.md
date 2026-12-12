# Changelog

Todas las versiones notables de NutricionAgent.

## [0.2.0] - Sin publicar (rama `develop`)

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
- Datos del usuario en `%LOCALAPPDATA%\NutricionAgent\`, independientes del ejecutable.

### Notas

- Ollama es una dependencia externa. Instalación: https://ollama.com/download/windows
- Modelo recomendado: `qwen3:4b-instruct-2507-q4_K_M`.
- Sin firma de código en esta versión.