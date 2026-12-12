
# NutricionAgent v0.2.0

NutricionAgent pasa a ser una **app de escritorio** con interfaz propia, proveedores de IA intercambiables, búsqueda de valores nutricionales en internet y un asistente que recuerda la conversación.

## Novedades

- **App de escritorio** (React sobre pywebview) con las vistas Hoy, Registro, Alimentos, Recetas, Asistente y Ajustes, en tema claro y oscuro. Se abre sin ventana de consola.
- **IA a elegir desde Ajustes:** Ollama (local), cualquier API compatible con OpenAI (basta con pegar la API Key; la app detecta el proveedor) o **Solo memoria**, sin IA.
- **API Key segura:** se guarda en el Administrador de credenciales de Windows, no en archivos.
- **Buscar alimentos en internet**, desde el formulario o pidiéndoselo al asistente:
  - **USDA FoodData Central** para alimentos genéricos (funciona sin clave).
  - **Open Food Facts** para productos envasados.
  - **Web con Tavily** (clave gratuita, 1000 búsquedas al mes), solo cuando lo pides. Cada número debe aparecer literalmente en la página y cada opción muestra la cita y el enlace.
- **Memoria del asistente:** entiende «agrégalos», «eso» o «lo mismo». Si al buscar dices cuánto comiste («188 g de huevos revueltos»), tras guardar el alimento aparece el botón **Registrar 188 g … hoy**.
- **Formularios más simples:** el ID se genera solo y los valores pueden escribirse para cualquier cantidad, tal como vienen en la etiqueta («30 g: 150 kcal»); la app los convierte a 100 g.
- La conversación con el asistente se mantiene al cambiar de pestaña.
- Confirmaciones con el estilo de la app y avisos legibles en modo oscuro.

La lista completa está en [`docs/CHANGELOG.md`](https://github.com/RenzoTM2705/NutricionAgent/blob/v0.2.0/docs/CHANGELOG.md).

## Instalación

1. Descarga `NutricionAgent-Setup-0.2.0.exe` desde los assets de esta release.
2. Ejecútalo. Por defecto se instala en `%LOCALAPPDATA%\Programs\NutricionAgent\` (sin permisos de administrador); puedes elegir otra carpeta.
3. Abre NutricionAgent desde el Menú Inicio y completa tu perfil en **Ajustes**.
4. En **Ajustes → Inteligencia artificial** elige el proveedor: Ollama (`https://ollama.com/download/windows`), una API remota o Solo memoria.

**Actualizar desde la 0.1.0:** ejecuta el instalador nuevo; usa la misma carpeta y **conserva tus datos**.

## Dónde están tus datos

- **Bóveda Markdown:** `%LOCALAPPDATA%\NutricionAgent\data\vault\`.
- **Backups:** `%LOCALAPPDATA%\NutricionAgent\data\backups\`.
- **Ajustes:** `%LOCALAPPDATA%\NutricionAgent\settings.json` y `.env`.
- **Claves** (IA, USDA, Tavily): Administrador de credenciales de Windows.

Al desinstalar, el instalador pregunta si borrar los datos. Por defecto se conservan.

## Requisitos

- Windows 10/11 (x64), con Microsoft Edge WebView2 (viene de serie).
- Para la IA local: Ollama 0.40 o superior y un modelo compatible (recomendado: `qwen3:4b-instruct-2507-q4_K_M`, unos 4 GB de VRAM).
- Para la búsqueda: conexión a internet. Sin conexión, la app sigue funcionando y los valores se escriben a mano.

## SHA256

`NutricionAgent-Setup-0.2.0.exe`:

`AFABDA99A561F1C387D97D382EE4E8CD21C3A755FD2C0D02E0C40C645200C7CE`

En PowerShell: `(Get-FileHash .\NutricionAgent-Setup-0.2.0.exe -Algorithm SHA256).Hash`

## Pendiente para futuras versiones

- Firma de código con certificado comercial.
- Actualización automática.
- Distribución para Linux y macOS.

---

# Cómo se publica una versión

1. Alinear la versión en `app/__init__.py`, `desktop/package.json` e `installer.iss` (`MyAppVersion`), y poner la fecha en `docs/CHANGELOG.md`.
2. Compilar la interfaz: `npm run build` en `desktop/`.
3. Generar el ejecutable: `.\.venv\Scripts\pyinstaller.exe --noconfirm --clean nutricionagent.spec`.
4. Generar el instalador: `ISCC.exe installer.iss` → `dist\NutricionAgent-Setup-X.Y.Z.exe`.
5. Calcular el SHA256 con `Get-FileHash` y copiarlo en este documento.
6. Crear el tag anotado `vX.Y.Z` y subirlo (`git push origin vX.Y.Z`).
7. Crear la release en GitHub con el tag, el título `NutricionAgent vX.Y.Z`, la primera parte de este documento como descripción y el instalador como asset.

8. Fusionar `develop` en `main` por pull request, para que la rama principal muestre la versión publicada.

La `v0.1.0` se etiquetó sobre `main`. La `v0.2.0` se etiquetó sobre `develop` y después `develop` se fusionó en `main` (el tag queda dentro de `main`).
