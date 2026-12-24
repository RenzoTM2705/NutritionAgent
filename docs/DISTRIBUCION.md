# Distribución de NutritionAgent

Documento de decisiones para el empaquetado y la distribución en Windows.

## Resumen

- Ejecutable sin consola generado con PyInstaller, en modo carpeta (`dist\NutritionAgent\`), con `nutritionagent.spec`.
- Instalador con Inno Setup (`installer.iss`).
- Publicación en GitHub Releases.
- Ollama es una dependencia externa y opcional. El instalador ofrece descargarlo, con la opción desmarcada por defecto.
- Los datos del usuario viven fuera del ejecutable, en `%LOCALAPPDATA%\NutritionAgent\`.
- Sin firma de código en esta fase.

## Dentro del ejecutable

- Código Python (`app/`).
- Interfaz compilada (`app/web/dist`, generada con `pnpm build` en `desktop/`), con el logo y el favicon de `desktop/public/`.
- `.env.example` (plantilla, para crear `.env` la primera vez).
- Icono `assets/nutritionagent.ico`. Lo usa el `.exe` y, a través de él, la ventana y la barra de tareas (pywebview toma el icono del ejecutable). El instalador lo usa con `SetupIconFile`.
- Metadatos de versión.

## Fuera del ejecutable

- `data/vault/` del usuario: `%LOCALAPPDATA%\NutritionAgent\data\vault\`.
- `data/backups/`: `%LOCALAPPDATA%\NutritionAgent\data\backups\`.
- `.env`: `%LOCALAPPDATA%\NutritionAgent\.env`.
- `settings.json`: `%LOCALAPPDATA%\NutritionAgent\settings.json`.
- Ollama: instalación aparte, `https://ollama.com/download/windows`.
- Modelos de IA: gestionados por Ollama (`OLLAMA_MODELS`).
- Claves (Administrador de credenciales de Windows, servicio `NutritionAgent`):
  `api_key:openai_compatible` (IA remota), `api_key:usda` y `api_key:tavily`
  (búsqueda de alimentos).

## Servicios externos de la búsqueda de alimentos

No añaden dependencias: se usan con `requests`, que ya va en el ejecutable.
Para que la búsqueda funcione en un equipo con cortafuegos, hacen falta
estos destinos HTTPS:

| Servicio | Dominio | Uso |
|---|---|---|
| USDA FoodData Central | `api.nal.usda.gov` | Genéricos; sin clave usa `DEMO_KEY` |
| Open Food Facts | `search.openfoodfacts.org`, `world.openfoodfacts.org` | Productos envasados |
| Tavily | `api.tavily.com` | Web, solo con la clave del usuario |

La ausencia de cualquiera de ellos no impide usar la app: la búsqueda informa
de qué fuente falló y el resto sigue funcionando.

Si existe un `settings.json` antiguo junto a la carpeta de datos, la app lo
copia a la nueva ubicación la primera vez que arranca.

## Requisito del sistema: WebView2

La interfaz de escritorio usa pywebview, que en Windows se apoya en
Microsoft Edge WebView2. Windows 10 y 11 lo incluyen de serie. Si una
máquina no lo tiene, la ventana no se abre: instala el runtime Evergreen
desde `https://developer.microsoft.com/microsoft-edge/webview2/`.

El instalador no descarga WebView2 automáticamente.

## Rutas en runtime congelado

En `app/config.py`:

- `PROJECT_ROOT` = `sys._MEIPASS` si `getattr(sys, "frozen", False)`, si no, `Path(__file__).resolve().parents[1]`.
- `data_dir`:
  - Si `NUTRITIONAGENT_DATA_DIR` está definida, se usa esa.
  - Si no, `%LOCALAPPDATA%\NutritionAgent\data\vault`.
  - En desarrollo (no congelado, sin variable), `PROJECT_ROOT/data/vault` como hasta ahora.
- `backup_root` = `data_dir.parent / "backups"`.
- `.env`:
  - Si existe `%LOCALAPPDATA%\NutritionAgent\.env`, se carga.
  - Si no, se carga `.env` en `PROJECT_ROOT` (modo desarrollo).
  - Si no existe ninguno, se usan valores por defecto.
  - El instalador crea `%LOCALAPPDATA%\NutritionAgent\.env` a partir de `.env.example`.

## Detección de Ollama

- En la app de escritorio, **Ajustes → Inteligencia artificial** prueba el proveedor (Ollama o API remota) y muestra si responde.
- Si no hay proveedor disponible, se puede elegir **Solo memoria**: los registros y cálculos siguen funcionando sin asistente.
- En la CLI (`NUTRITIONAGENT_CLI=1`), `app/setup/checks.py` comprueba Ollama y el asistente de configuración ofrece el modo solo memoria.
- Al final, el instalador ofrece abrir la página de descarga de Ollama. El README lo explica.

## Preservación de datos

- El instalador nunca borra `%LOCALAPPDATA%\NutritionAgent\`.
- Al desinstalar, pregunta si borrar datos. Por defecto, no.
- Las actualizaciones sobrescriben el ejecutable y los recursos, no los datos.

## Herramientas de build

- **PyInstaller** para generar el ejecutable.
- **Inno Setup** para el instalador.
- **GitHub Releases** para publicar.

No entran en `requirements.txt` de runtime. Se documentan en `requirements-dev.txt` (opcional).

## Estructura del instalador

- Nombre: `NutritionAgent-Setup-<version>.exe`.
- Instala en `%LOCALAPPDATA%\Programs\NutritionAgent\` (por usuario, sin admin).
- Crea accesos directos en Menú Inicio y Escritorio (opcional).
- Crea `%LOCALAPPDATA%\NutritionAgent\.env` a partir de `.env.example`.
- Crea `%LOCALAPPDATA%\NutritionAgent\data\vault\` con la estructura mínima.
- Al desinstalar, ofrece borrar datos.

## Versionado

- La versión actual es `0.5.0`. Debe coincidir en `app/__init__.py`, `desktop/package.json` e `installer.iss` (`MyAppVersion`).
- Cada release actualiza `docs/CHANGELOG.md` y `docs/RELEASE.md` (notas, SHA256 y pasos para publicar) y crea su tag de Git. Publicadas: `v0.1.0` (2026-11-13) `v0.2.0` (2026-12-12), `v0.3.0` (2026-12-16) y `v0.5.0` (2026-12-23).
- Para la siguiente versión, sube el número en los tres archivos y abre una sección nueva `## [Sin publicar]` en el CHANGELOG.

## Prueba en máquina limpia

VM o usuario de Windows sin Python ni VS Code:

1. Instalar el Setup.
2. Abrir NutritionAgent desde el Menú Inicio.
3. Comprobar que el logo aparece en el instalador, en el acceso directo, en la ventana y en la barra lateral.
4. Completar el perfil en Ajustes y elegir un proveedor de IA (Ollama, API remota o solo memoria).
5. Buscar un alimento en internet (por ejemplo, «palta») y guardar una opción
   de USDA.
6. Registrar un item.
7. Salir.
8. Reabrir y verificar que los datos persisten.
9. Desinstalar y verificar que los datos no se borran por defecto.

## Pendiente (futuras fases)

- Firma de código con certificado.
- Auto-update.
- Distribución para Linux/macOS.
- Integración adicional con Obsidian (no necesaria: los archivos ya son Markdown).