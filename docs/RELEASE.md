# NutritionAgent v0.3.0

**NutricionAgent pasa a llamarse NutritionAgent** y estrena un rediseño completo centrado en el chat con el agente, un avatar animado y un agente que investiga en la web con fuentes.

## Novedades

- **Chat como pantalla principal**, al estilo de los asistentes conversacionales, con el **avatar animado** del agente y el **resumen del día** en un panel lateral (calorías, macros, balance y comidas). El historial y los reportes se abren desde ese panel.
- **Tres pestañas**: Chat, **Alimentación** (alimentos y recetas con su ficha) y **Configuración**.
- **Nueva identidad**: negro y verde neón, nuevo logo, icono y pantalla de arranque.
- **El agente investiga**: responde preguntas de nutrición con fuentes citadas, propone recetas de la web emparejadas con tus alimentos y sugiere qué comer para llegar a tus objetivos. Lee las páginas completas (Tavily avanzado y, con Gemini, la herramienta URL Context) y comprueba cada cifra contra la página.
- **Google AI Studio gratis con solo la clave**: la app lista los modelos, usa por defecto `gemini-flash-lite-latest` y avisa si eliges un modelo **de pago**.
- Solo atiende alimentación, nutrición, recetas, actividad física y el uso de la app.

La lista completa está en [`docs/CHANGELOG.md`](https://github.com/RenzoTM2705/NutritionAgent/blob/v0.3.0/docs/CHANGELOG.md).

## Instalación

1. Descarga `NutritionAgent-Setup-0.3.0.exe` desde los assets de esta release.
2. Ejecútalo. Por defecto se instala en `%LOCALAPPDATA%\Programs\NutritionAgent\` (sin permisos de administrador).
3. Abre NutritionAgent desde el Menú Inicio y completa tu perfil en **Configuración → Perfil**.
4. En **Configuración → Inteligencia artificial** elige el proveedor: Ollama, una API remota (por ejemplo, tu clave gratuita de Google AI Studio) o Solo memoria.

**Actualizar desde la 0.2.0:** ejecuta el instalador nuevo. La app copia tus datos, ajustes y claves de NutricionAgent a NutritionAgent, sin borrar nada de la carpeta antigua.

## Dónde están tus datos

- **Bóveda Markdown:** `%LOCALAPPDATA%\NutritionAgent\data\vault\`.
- **Backups:** `%LOCALAPPDATA%\NutritionAgent\data\backups\`.
- **Ajustes:** `%LOCALAPPDATA%\NutritionAgent\settings.json` y `.env`.
- **Claves** (IA, USDA, Tavily): Administrador de credenciales de Windows, servicio `NutritionAgent`.

Al desinstalar, el instalador pregunta si borrar los datos. Por defecto se conservan.

## Requisitos

- Windows 10/11 (x64), con Microsoft Edge WebView2 (viene de serie).
- IA: Ollama 0.40 o superior con un modelo (recomendado `qwen3:4b-instruct-2507-q4_K_M`), una API compatible con OpenAI o ninguna (modo Solo memoria).
- Para que el agente investigue: un proveedor de IA y la clave gratuita de Tavily.

## SHA256

`NutritionAgent-Setup-0.3.0.exe`:

`43F3160B15A118DD89C9E85BB77504D28577AECF4F88C5A00FB53A1588F61FDA`

En PowerShell: `(Get-FileHash .\NutritionAgent-Setup-0.3.0.exe -Algorithm SHA256).Hash`

## Pendiente para futuras versiones

- Firma de código con certificado comercial.
- Actualización automática.
- Distribución para Linux y macOS.

---

# Cómo se publica una versión

1. Alinear la versión en `app/__init__.py`, `desktop/package.json` e `installer.iss` (`MyAppVersion`), y poner la fecha en `docs/CHANGELOG.md`.
2. Compilar la interfaz: `pnpm build` en `desktop/`.
3. Generar el ejecutable: `.\.venv\Scripts\pyinstaller.exe --noconfirm --clean nutritionagent.spec`.
4. Generar el instalador: `ISCC.exe installer.iss` → `dist\NutritionAgent-Setup-X.Y.Z.exe`.
5. Calcular el SHA256 con `Get-FileHash` y copiarlo en este documento.
6. Crear el tag anotado `vX.Y.Z` y subirlo (`git push origin vX.Y.Z`).
7. Crear la release en GitHub con el tag, el título `NutritionAgent vX.Y.Z`, la primera parte de este documento como descripción y el instalador como asset.

8. Fusionar `develop` en `main` por pull request, para que la rama principal muestre la versión publicada.

La `v0.1.0` se etiquetó sobre `main`. La `v0.2.0` se etiquetó sobre `develop` y después `develop` se fusionó en `main` (el tag queda dentro de `main`). La `v0.3.0` se etiquetó sobre `main` tras fusionar `develop` por pull request.
