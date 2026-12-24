# NutritionAgent v0.5.0

El agente investiga en literatura médica, estima comidas, importa tus recetas y admite extensiones. Reúne también los cambios de la 0.4.0, que no se publicó por separado.

## Novedades

- **Investigación con literatura médica** (Europe PMC y PubMed, gratis y sin clave), con modos Auto, Web y Profundo. Cada cifra se comprueba contra la fuente que cita.
- **Estimación de comidas**: ingredientes, porciones, rango y confianza en una tarjeta editable. Nada se guarda sin confirmarlo.
- **Importar recetas** desde texto, enlace, foto, PDF o Word, y **leer etiquetas** con una foto.
- **Sodio, potasio, fósforo, fibra, azúcares y grasa saturada**, y búsqueda por código de barras. Si falta un dato, el total dice «al menos».
- **Siguiente paso** tras cada respuesta, con botones que funcionan según tu configuración.
- **Extensiones** (`.nutriext`): paquetes de datos, sin código, con límites y avisos para un caso concreto.
- **Vista Salud**, solo con una extensión de salud activa: agua, presión, peso, análisis, hábitos y una hoja para la consulta. **La app no incluye ninguna extensión de salud y no sustituye la atención médica.**
- **Más privacidad**: a una IA remota ya no se envían tu perfil ni los totales del día, y se pregunta antes de enviar un mensaje que parezca traer datos de salud.

La lista completa está en [`docs/CHANGELOG.md`](https://github.com/RenzoTM2705/NutritionAgent/blob/v0.5.0/docs/CHANGELOG.md).

## Instalación

1. Descarga `NutritionAgent-Setup-0.5.0.exe` desde los assets de esta release.
2. Ejecútalo. Por defecto se instala en `%LOCALAPPDATA%\Programs\NutritionAgent\` (sin permisos de administrador).
3. Abre NutritionAgent desde el Menú Inicio y completa tu perfil en **Configuración → Perfil**.
4. En **Configuración → Inteligencia artificial** elige el proveedor: Ollama, una API remota (por ejemplo, tu clave gratuita de Google AI Studio) o Solo memoria.

**Actualizar desde la 0.3.0:** ejecuta el instalador nuevo; tus datos se conservan. Los alimentos y recetas que guardes con datos nuevos **no se pueden abrir después con la 0.3.0**. La app guarda antes una copia en `backups`.

## Dónde están tus datos

- **Bóveda Markdown:** `%LOCALAPPDATA%\NutritionAgent\data\vault\`.
- **Backups:** `%LOCALAPPDATA%\NutritionAgent\data\backups\`.
- **Ajustes:** `%LOCALAPPDATA%\NutritionAgent\settings.json` y `.env`.
- **Claves** (IA, USDA, Tavily): Administrador de credenciales de Windows, servicio `NutritionAgent`.

Al desinstalar, el instalador pregunta si borrar los datos. Por defecto se conservan.

## Requisitos

- Windows 10/11 (x64), con Microsoft Edge WebView2 (viene de serie).
- IA: Ollama 0.40 o superior con un modelo (recomendado `qwen3:4b-instruct-2507-q4_K_M`), una API compatible con OpenAI o ninguna (modo Solo memoria).
- Para que el agente investigue: un proveedor de IA. La clave gratuita de Tavily añade la web general.

## SHA256

`NutritionAgent-Setup-0.5.0.exe`:

`1807F7F761DBC149682CC053D7A0CCCB21AD6210BCEE10FE0B512E027A9584B2`

En PowerShell: `(Get-FileHash .\NutritionAgent-Setup-0.5.0.exe -Algorithm SHA256).Hash`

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

La `v0.1.0` se etiquetó sobre `main`. La `v0.2.0` se etiquetó sobre `develop` y después `develop` se fusionó en `main` (el tag queda dentro de `main`). La `v0.3.0` se etiquetó sobre `main` tras fusionar `develop` por pull request. La `v0.5.0` siguió el mismo proceso e incluye la 0.4.0.
